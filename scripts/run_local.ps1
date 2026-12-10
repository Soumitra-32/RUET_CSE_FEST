# Install deps, run all tests, start the server, replay Night 0 against it.
python -m pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q tests/
Start-Process -NoNewWindow python -ArgumentList "-m","uvicorn","app.server:app","--port","8000","--workers","1"
Start-Sleep -Seconds 2
python tests/replay.py http://127.0.0.1:8000
python tests/loadtest.py http://127.0.0.1:8000
