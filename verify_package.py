from pathlib import Path
import ast

root = Path(__file__).parent
app_path = root / "app.py"
app_source = app_path.read_text(encoding="utf-8")
ast.parse(app_source)

required_routes = {"/", "/settings", "/health", "/ask"}
found_routes = set()
tree = ast.parse(app_source)

for node in ast.walk(tree):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr == "route"
                and decorator.args
            ):
                route = decorator.args[0]
                if isinstance(route, ast.Constant) and isinstance(route.value, str):
                    found_routes.add(route.value)

missing = required_routes - found_routes
assert not missing, f"Missing routes: {sorted(missing)}"
assert "debug=False" in app_source, "Production-safe debug setting is missing"
assert "MAX_CONTENT_LENGTH" in app_source, "Request size limit is missing"
assert "_decode_image" in app_source, "Image validation is missing"
assert "_normalise_history" in app_source, "History validation is missing"

required_files = [
    "static/script.js",
    "static/settings.js",
    "static/style.css",
    "static/settings.css",
    "templates/index.html",
    "templates/settings.html",
    "requirements.txt",
    ".gitignore",
    "HARDENING_NOTES.md",
]

for relative in required_files:
    assert (root / relative).exists(), f"Missing package file: {relative}"

print("JARVIS hardened package verification passed.")
print(f"Routes verified: {', '.join(sorted(found_routes))}")
print("Backend and package safety markers verified.")
