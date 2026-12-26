#!/bin/sh
# Start the image as compose.yaml does, on tiny databases and without a model, and check its pages.
# Usage: sh tests/smoke_image.sh <image>
set -eu
image=$1
docker run --rm --entrypoint python "$image" -c "import os; assert os.getuid() == 10001"
name=queryproof-smoke-$$
trap 'docker rm -f "$name" > /dev/null; docker volume rm "$name" > /dev/null' EXIT
docker volume create "$name" > /dev/null
docker run --rm -u 0 -v "$name:/databases" --entrypoint python "$image" -c "
import json, pathlib, sqlite3
from queryproof.linking import build_value_index
for name in json.load(open('configs/databases.json')):
    file = pathlib.Path('/databases', name, name + '.sqlite')
    file.parent.mkdir()
    connection = sqlite3.connect(file)
    connection.executescript('CREATE TABLE item (name TEXT); INSERT INTO item VALUES (\'lamp\');')
    connection.close()
    build_value_index(file)
"
docker run -d --name "$name" --read-only --tmpfs /tmp --tmpfs /traces:uid=10001 --cap-drop ALL \
    --security-opt no-new-privileges:true -v "$name:/databases:ro" "$image" \
    --base-url=http://127.0.0.1:1/v1 --model=none > /dev/null
docker exec -i "$name" python - <<'PYTHON'
import json, time, urllib.error, urllib.request

def get(path, data=None):
    request = urllib.request.Request(
        "http://127.0.0.1:8000" + path, data, {"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(request) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()

for _ in range(60):
    try:
        status, body = get("/healthz")
        break
    except urllib.error.URLError:
        time.sleep(0.5)
assert json.loads(body) == {"status": "ok", "model_ready": False}, body
assert get("/")[0] == get("/evaluation.html")[0] == get("/api/results")[0] == 200
assert b"lamp" not in get("/api/databases/movie/schema")[1] and get("/api/databases")[0] == 200
question = json.dumps({"database": "movie", "question": "Which items?"}).encode()
assert get("/api/ask", question)[0] == 503  # The model is not running.
assert get("/api/ask", b"x" * 20_000)[0] == 413
print("image works")
PYTHON
