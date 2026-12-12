$root = $PSScriptRoot
Start-Process powershell -ArgumentList "-NoExit","-Command","cd '$root\demo-target'; ..\backend\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 9000"
Start-Process powershell -ArgumentList "-NoExit","-Command","cd '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:get_app --factory --host 127.0.0.1 --port 8000"
