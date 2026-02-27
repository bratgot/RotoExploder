import nuke
import sys
import os

# Add RotoExploder folder to paths
roto_exploder_path = os.path.join(os.path.expanduser('~'), '.nuke', 'RotoExploder')
if os.path.exists(roto_exploder_path):
    nuke.pluginAddPath(roto_exploder_path)
    if roto_exploder_path not in sys.path:
        sys.path.insert(0, roto_exploder_path)
    print(f"Loaded RotoExploder from: {roto_exploder_path}")