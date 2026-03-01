import browser_cookie3
import sys
import json

def extract_cookies():
    try:
        cookies = browser_cookie3.chrome(domain_name='x.com')
        auth_token = None
        ct0 = None

        for cookie in cookies:
            if cookie.name == 'auth_token' and cookie.value:
                auth_token = cookie.value
            elif cookie.name == 'ct0' and cookie.value:
                ct0 = cookie.value

        if auth_token and ct0:
            # Output as JSON for reliable parsing
            print(json.dumps({
                "AUTH_TOKEN": auth_token,
                "CT0": ct0,
                "status": "success"
            }))
            return 0
        else:
            print(json.dumps({
                "status": "error",
                "message": "Could not find both auth_token and ct0",
                "has_auth_token": bool(auth_token),
                "has_ct0": bool(ct0)
            }))
            return 1

    except Exception as e:
        print(json.dumps({
            "status": "error",
            "message": str(e)
        }))
        return 1

if __name__ == "__main__":
    sys.exit(extract_cookies())
