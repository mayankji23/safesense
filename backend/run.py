import uvicorn
import sys
import os

# Add backend root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    print("=" * 70)
    print(" [SafeSense] Starting AI Surveillance Backend Server")
    print(" Server URL: http://localhost:8000")
    print(" API Documentation: http://localhost:8000/docs")
    print(" Web Application UI: http://localhost:8000/app/index.html")
    print("=" * 70)
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
