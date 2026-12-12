# Demo Target API

Deliberately buggy API used to demo the API Incident Triage Agent. Use only for testing.

| Endpoint | Deliberate behavior |
|---|---|
| GET /api/healthy | Correct (control case) |
| POST /api/users | 500 when `nickname` is set; spec says 201 |
| GET /api/orders/{id} | 200 but missing required `currency` |
| GET /api/slow | Sleeps 15 s (timeout scenario) |
| GET /api/teapot | 418, undocumented in spec |

Run with spec:    uvicorn main:app --port 9000
Run without spec: uvicorn main_nospec:app --port 9001

Render settings: root directory `demo-target`, build `pip install -r requirements.txt`,
start `uvicorn main:app --host 0.0.0.0 --port $PORT`.
Deploy a second service with `main_nospec:app` for the "spec missing" scenario.
