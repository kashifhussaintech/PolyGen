"""Interactive local sign-in smoke check."""
from owner_prompt import login
import httpx

if __name__ == "__main__":
    base = "http://127.0.0.1:8000/api"
    session = login(base)
    response = httpx.post(base + "/auth/logout", headers={"Authorization": "Bearer " + session}, trust_env=False)
    print("Login succeeded. Sign-out status", response.status_code)
