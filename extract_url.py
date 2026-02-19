import re

with open('server.log', 'r', encoding='mbcs', errors='ignore') as f:
    content = f.read()
    
# Find ngrok URL
match = re.search(r'ngrok tunnel "(https://[^"]+)"', content)
if match:
    print(f"FOUND_URL: {match.group(1)}")
else:
    print("URL_NOT_FOUND")

# Find Callback rule
if "'/callback'" in content or "<Rule '/callback'" in content:
    print("ROUTE_CALLBACK_FOUND")
else:
    print("ROUTE_CALLBACK_NOT_FOUND")
