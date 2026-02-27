import nuke
import sys
import os

# Ensure paths are set
roto_exploder_path = os.path.join(os.path.expanduser('~'), '.nuke', 'RotoExploder')
if os.path.exists(roto_exploder_path) and roto_exploder_path not in sys.path:
    sys.path.insert(0, roto_exploder_path)


# Load RotoExploder menu
if os.path.exists(roto_exploder_path):
    try:
        # Import with alias to avoid conflicts
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "exploder_menu",
            os.path.join(roto_exploder_path, "roto_menu.py")
        )
        exploder_menu = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(exploder_menu)
        exploder_menu.register_menu()
        print("RotoExploder menu loaded successfully")
    except Exception as e:
        print(f"Error loading RotoExploder menu: {e}")