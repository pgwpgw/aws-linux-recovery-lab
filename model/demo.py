"""Local CPU experiment. Train a nearest-centroid model and exercise a release gate."""
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import math
from pathlib import Path
import tempfile
from threading import Thread


def predict(bundle, pixels):
    if not isinstance(pixels, list) or len(pixels) != 64 or not all(
        type(x) in (float, int) and 0 <= x <= 16 for x in pixels
    ):
        raise ValueError("expected 64 grayscale values in [0, 16]")
    distances = [math.dist(pixels, center) for center in bundle["centers"]]
    return bundle["labels"][distances.index(min(distances))]


def load(path):
    data = json.loads(path.read_text())
    if sorted(data["labels"]) != list(range(10)) or len(data["centers"]) != 10:
        raise ValueError("label or center count")
    if any(len(c) != 64 or not all(math.isfinite(x) and 0 <= x <= 16 for x in c)
           for c in data["centers"]):
        raise ValueError("invalid center")
    return data


def promote(server, path, probes):
    candidate = load(path)
    for sample, expected in probes:
        actual = predict(candidate, sample)
        if actual != expected:
            print(f"reject {candidate['version']}: expected {expected}, got {actual}")
            return False
    # Keep serving the previous model until the candidate passes.
    server.active = candidate
    return True


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        body = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/livez":
            self.reply(200, {"live": True})
        elif self.path == "/readyz":
            model = self.server.active
            self.reply(200 if model else 503, {"version": model["version"] if model else None})
        else:
            self.reply(404, {})

    def do_POST(self):
        if self.path != "/predict":
            return self.reply(404, {})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 4096:
                raise ValueError("size")
            pixels = json.loads(self.rfile.read(size))
            model = self.server.active
            if model is None:
                return self.reply(503, {"error": "no model"})
            result = predict(model, pixels)
        except (ValueError, TypeError):
            return self.reply(400, {"error": "bad input"})
        self.reply(200, {"version": model["version"], "digit": result})


def call(server, path, payload=None):
    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        c.request("POST" if payload is not None else "GET", path,
                  body=json.dumps(payload) if payload is not None else None)
        r = c.getresponse()
        body = json.loads(r.read())
        print(path, r.status, json.dumps(body, separators=(",", ":")))
        return r.status, body
    finally:
        c.close()


def experiment(server, directory):
    from sklearn.datasets import load_digits
    x, y = load_digits(return_X_y=True)
    # Only the first 1,400 examples contribute to the class centroids.
    centers = [x[:1400][y[:1400] == i].mean(axis=0).tolist() for i in range(10)]
    sample, expected = x[1405].tolist(), int(y[1405])
    assert expected == 7
    one_probe = [(sample, expected)]
    labels = list(range(10))
    swapped = labels.copy()
    swapped[1], swapped[7] = swapped[7], swapped[1]
    for name, order in (("v1", labels), ("v2", swapped), ("v3", labels)):
        (directory / name).write_text(json.dumps(dict(version=name, labels=order, centers=centers)))
    print("1. Cold start")
    assert call(server, "/livez")[0] == 200
    assert call(server, "/readyz")[0] == 503
    assert call(server, "/predict", sample)[0] == 503
    print("2. Load-only check, swapped labels 1 and 7")
    server.active = load(directory / "v2")
    assert call(server, "/readyz")[0] == 200
    assert call(server, "/predict", sample) == (200, {"version": "v2", "digit": 1})
    print("3. Restore v1 and check a known input before switching")
    assert promote(server, directory / "v1", one_probe)
    assert not promote(server, directory / "v2", one_probe)
    assert call(server, "/predict", sample) == (200, {"version": "v1", "digit": 7})
    print("4. Corrected labels")
    assert promote(server, directory / "v3", one_probe)
    assert call(server, "/readyz") == (200, {"version": "v3"})
    assert call(server, "/predict", sample) == (200, {"version": "v3", "digit": 7})
    assert call(server, "/predict", [0, 1])[0] == 400
    print("5. Swap 3 and 8 instead. The 7-only check misses it.")
    other = labels.copy()
    other[3], other[8] = other[8], other[3]
    bad = directory / "v4"
    bad.write_text(json.dumps(dict(version="v4", labels=other, centers=centers)))
    assert predict(load(bad), sample) == expected
    print("v4: single probe 7 passed")
    # Use the original v1 reference, not the candidate, for the expected mapping.
    reference = load(directory / "v1")
    mapping = list(zip(reference["centers"], reference["labels"]))
    probes = one_probe + mapping
    assert promote(server, directory / "v3", probes)
    assert not promote(server, bad, probes)
    assert call(server, "/predict", reference["centers"][3]) == (200, {"version": "v3", "digit": 3})
    # Exclude the release probe itself from this descriptive count.
    remaining = [i for i in range(1400, len(y)) if i != 1405]
    correct = sum(predict(server.active, x[i].tolist()) == int(y[i]) for i in remaining)
    print(f"Other held-out digits: {correct}/{len(remaining)} correct")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to execute all assertions")
    with tempfile.TemporaryDirectory() as tmp, HTTPServer(("127.0.0.1", 0), Handler) as service:
        service.active = None
        thread = Thread(target=service.serve_forever, daemon=True)
        thread.start()
        try:
            experiment(service, Path(tmp))
        finally:
            service.shutdown()
            thread.join()
