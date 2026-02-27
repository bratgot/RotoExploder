import nuke
import nukescripts
import re
import gc

try:
    from PySide2 import QtWidgets, QtCore, QtGui
except ImportError:
    from PySide6 import QtWidgets, QtCore, QtGui


def sanitize_node_name(name):
    """
    Remove illegal characters from node names.
    Nuke doesn't allow: spaces, slashes, dots at start, special chars
    """
    # Replace common problematic characters
    replacements = {
        ' ': '_',
        '/': '_',
        '\\': '_',
        '.': '_',
        '(': '',
        ')': '',
        '[': '',
        ']': '',
        '{': '',
        '}': '',
        ':': '_',
        ';': '_',
        '|': '_',
        '<': '',
        '>': '',
        '?': '',
        '*': '',
        '"': '',
        "'": '',
        '!': '',
        '@': '',
        '#': '',
        '$': '',
        '%': '',
        '^': '',
        '&': '',
        '+': '',
        '=': '',
        ',': '_',
    }
    
    for old, new in replacements.items():
        name = name.replace(old, new)
    
    # Remove any remaining non-alphanumeric chars (except underscore and hyphen)
    name = re.sub(r'[^\w\-]', '_', name)
    
    # Remove consecutive underscores
    name = re.sub(r'_+', '_', name)
    
    # Remove leading/trailing underscores
    name = name.strip('_')
    
    # Can't start with a number
    if name and name[0].isdigit():
        name = 'Roto_' + name
    
    # Ensure not empty
    if not name:
        name = 'Roto_1'
    
    # Nuke has max length ~64 chars
    if len(name) > 60:
        name = name[:60].rstrip('_')
    
    return name


def analyze_roto_structure(roto_node):
    """
    Analyze a Roto node's structure and return stats.
    Returns dict with layers, shapes, total points, etc.
    """
    curves = roto_node['curves']
    root = curves.rootLayer
    
    stats = {
        'layers': [],
        'total_shapes': 0,
        'total_points': 0,
        'max_depth': 0
    }
    
    def traverse_layer(layer, depth=0, parent_path=""):
        stats['max_depth'] = max(stats['max_depth'], depth)
        
        layer_info = {
            'name': layer.name,
            'depth': depth,
            'path': f"{parent_path}/{layer.name}" if parent_path else layer.name,
            'shapes': [],
            'sublayers': [],
            'total_points': 0
        }
        
        for item in layer:
            item_type = type(item).__name__
            
            if item_type == 'Shape':
                num_points = len(item)
                layer_info['shapes'].append({
                    'name': item.name,
                    'points': num_points,
                    'type': item_type
                })
                layer_info['total_points'] += num_points
                stats['total_shapes'] += 1
                stats['total_points'] += num_points
            
            elif item_type == 'Layer':
                sublayer_info = traverse_layer(item, depth + 1, layer_info['path'])
                layer_info['sublayers'].append(sublayer_info)
                layer_info['total_points'] += sublayer_info['total_points']
        
        return layer_info
    
    root_info = traverse_layer(root)
    stats['layers'] = [root_info]
    
    return stats


def explode_roto_to_nodes(roto_node, mode='layer', merge_mode='over', position_offset=150, max_depth=None):
    """
    Explode a Roto node into multiple nodes - OPTIMIZED VERSION.
    """
    
    if roto_node.Class() not in ['Roto', 'RotoPaint']:
        print("ERROR: Selected node must be Roto or RotoPaint")
        return []
    
    # OPTIMIZATION: Disable viewer updates
    viewer_nodes = []
    try:
        for v in nuke.allNodes('Viewer'):
            if not v['pause'].value():
                v['pause'].setValue(True)
                viewer_nodes.append(v)
    except:
        pass
    
    try:
        curves = roto_node['curves']
        root = curves.rootLayer
        
        created_nodes = []
        base_xpos = roto_node.xpos()
        base_ypos = roto_node.ypos()
        current_ypos = base_ypos + position_offset
        
        input_node = roto_node.input(0)
        
        print(f"\n{'='*60}")
        print(f"Starting optimized explosion in '{mode}' mode...")
        if max_depth is not None:
            print(f"Max depth: {max_depth} level(s)")
        else:
            print(f"Max depth: ALL levels")
        print(f"{'='*60}")
        
        if mode == 'layer':
            created_nodes = explode_by_layer_optimized(roto_node, root, base_xpos, current_ypos, position_offset, max_depth)
        else:
            created_nodes = explode_by_shape_optimized(roto_node, root, base_xpos, current_ypos, position_offset)
        
        if not created_nodes:
            print("WARNING: No shapes found to explode")
            return []
        
        print(f"\nCreated {len(created_nodes)} nodes, building merge tree...")
        
        if len(created_nodes) > 1:
            merge_tree = create_merge_tree(created_nodes, input_node, merge_mode, base_xpos, current_ypos + position_offset)
            created_nodes.append(merge_tree)
        elif input_node:
            created_nodes[0].setInput(0, input_node)
        
        roto_node['disable'].setValue(True)
        
        print(f"{'='*60}")
        print(f"✓ Explosion complete: {len(created_nodes)} total nodes created")
        print(f"{'='*60}\n")
        
        return created_nodes
    
    finally:
        for v in viewer_nodes:
            try:
                v['pause'].setValue(False)
            except:
                pass


def explode_by_layer_optimized(roto_node, root, base_xpos, start_ypos, offset, max_depth=None):
    nodes = []
    current_ypos = start_ypos

    def get_all_layers(layer, depth=0):
        result = []
        shapes = [item for item in layer if type(item).__name__ == 'Shape']
        sublayers = [item for item in layer if type(item).__name__ == 'Layer']
        if shapes:
            result.append((layer, depth))
        for sub in sublayers:
            result.extend(get_all_layers(sub, depth + 1))
        return result

    layers_with_shapes = get_all_layers(root)
    print(f"Found {len(layers_with_shapes)} layers with shapes:")
    for layer, depth in layers_with_shapes:
        print(f"  depth {depth}: '{layer.name}'")

    if not layers_with_shapes:
        return nodes

    task = nuke.ProgressTask(f"Exploding {len(layers_with_shapes)} layers")

    try:
        for i, (layer, depth) in enumerate(layers_with_shapes):
            if task.isCancelled():
                break

            task.setProgress(int(100 * i / len(layers_with_shapes)))
            task.setMessage(f"Layer {i+1}/{len(layers_with_shapes)}: {layer.name}")

            # Duplicate the whole node
            nuke.selectAll()
            nuke.invertSelection()
            roto_node.setSelected(True)
            nuke.nodeCopy('%clipboard%')
            nuke.selectAll()
            nuke.invertSelection()
            new_roto = nuke.nodePaste('%clipboard%')

            safe_name = sanitize_node_name(f"{roto_node.name()}_{layer.name}")
            try:
                new_roto.setName(safe_name)
            except:
                pass

            new_roto.setXYpos(base_xpos + (depth * 100), current_ypos)

            # Now delete everything EXCEPT shapes in this layer
            new_curves = new_roto['curves']
            new_root = new_curves.rootLayer

            def keep_only_layer(lyr, target_layer):
                # If target IS this layer, remove all sublayers, keep shapes
                if lyr.name == target_layer.name:
                    to_remove = []
                    for i, item in enumerate(lyr):
                        if type(item).__name__ == 'Layer':
                            to_remove.append(i)
                    for i in reversed(to_remove):
                        lyr.remove(i)
                    return

                # Otherwise remove items that don't lead to target
                def contains_target(search_lyr, target_name):
                    for child in search_lyr:
                        if type(child).__name__ == 'Layer':
                            if child.name == target_name:
                                return True
                            if contains_target(child, target_name):
                                return True
                    return False

                to_remove = []
                for i, item in enumerate(lyr):
                    if type(item).__name__ == 'Shape':
                        to_remove.append(i)
                    elif type(item).__name__ == 'Layer':
                        if item.name == target_layer.name:
                            keep_only_layer(item, target_layer)
                        elif contains_target(item, target_layer.name):
                            keep_only_layer(item, target_layer)
                        else:
                            to_remove.append(i)
                for i in reversed(to_remove):
                    lyr.remove(i)

            keep_only_layer(new_root, layer)

            # Debug - count what's left
           

            print(f"  >> Created node for '{layer.name}'")
            nodes.append(new_roto)
            current_ypos += offset

    finally:
        del task

    return nodes



def explode_by_shape_optimized(roto_node, root, base_xpos, start_ypos, offset, chunk_size=50):
    """Create one Roto node per shape - OPTIMIZED with chunking"""
    nodes = []
    current_ypos = start_ypos
    
    def collect_shapes(layer, shapes_list, path=""):
        for item in layer:
            item_type = type(item).__name__
            
            if item_type == 'Shape':
                shapes_list.append({
                    'shape': item,
                    'path': f"{path}/{layer.name}" if path else layer.name,
                    'layer': layer
                })
            elif item_type == 'Layer':
                collect_shapes(item, shapes_list, f"{path}/{layer.name}" if path else layer.name)
    
    # Collect all shapes
    all_shapes = []
    collect_shapes(root, all_shapes)
    total = len(all_shapes)
    
    if total == 0:
        return nodes
    
    # Progress bar
    task = nuke.ProgressTask(f"Exploding {total} shapes")
    
    try:
        # Process in chunks for memory efficiency
        for chunk_start in range(0, total, chunk_size):
            if task.isCancelled():
                nuke.message("Explosion cancelled by user")
                break
            
            chunk_end = min(chunk_start + chunk_size, total)
            chunk = all_shapes[chunk_start:chunk_end]
            
            print(f"Processing shapes {chunk_start+1}-{chunk_end} of {total}...")
            
            for i, shape_info in enumerate(chunk):
                global_index = chunk_start + i
                
                # Update progress
                task.setProgress(int(100 * global_index / total))
                task.setMessage(f"Shape {global_index+1}/{total}: {shape_info['shape'].name}")
                
                shape = shape_info['shape']
                safe_name = sanitize_node_name(f"{roto_node.name()}_{shape.name}")
                
                try:
                    # Create Roto node (no inpanel parameter)
                    new_roto = nuke.nodes.Roto()
                    
                    try:
                        new_roto.setName(safe_name)
                    except:
                        pass
                    
                    new_roto.setXYpos(base_xpos, current_ypos)
                    
                    # Clone shape
                    new_curves = new_roto['curves']
                    new_root = new_curves.rootLayer

                    shape = shape_info['shape']
                    
                    # 1. Get the world matrix for this specific shape
                    world_matrix = get_combined_matrix(shape)
                    
                    cloned_shape = shape.clone()

                    # 2. Iterate through control points and bake the matrix
                    for cp in cloned_shape:
                        # Center point
                        p = cp.center.getPosition(nuke.frame())
                        v = world_matrix * nuke.math.Vector4(p[0], p[1], 1, 1)
                        cp.center.setPosition([v.x, v.y, v.z], nuke.frame())
                        
                        # Left and Right Tangent handles
                        for h in [cp.leftTangent, cp.rightTangent]:
                            hp = h.getPosition(nuke.frame())
                            hv = world_matrix * nuke.math.Vector4(hp[0], hp[1], 1, 1)
                            h.setPosition([hv.x, hv.y, hv.z], nuke.frame())

                    new_root.append(cloned_shape)
                    # --- END OF THE MATRIX FIX ---
                    
                    nodes.append(new_roto)
                    current_ypos += offset
                    
                except Exception as e:
                    print(f"ERROR creating node for shape '{shape.name}': {e}")
            
            # MEMORY OPTIMIZATION: Force garbage collection after each chunk
            gc.collect()
    
    finally:
        del task
    
    return nodes


def copy_layer_attributes(source_layer, target_layer):
    """Copy layer attributes like transform, visibility, etc."""
    try:
        # Copy visibility and locked state
        target_layer.setVisible(source_layer.getVisible())
        target_layer.locked = source_layer.locked
    except Exception as e:
        pass  # Skip if attributes can't be copied


def create_merge_tree(nodes, input_node, merge_mode='over', base_xpos=0, base_ypos=0):
    """
    Create an optimized binary merge tree for multiple nodes.
    Binary tree is more efficient than linear stacking.
    """
    
    if len(nodes) == 0:
        return None
    
    if len(nodes) == 1:
        if input_node:
            nodes[0].setInput(0, input_node)
        return nodes[0]
    
    print(f"Building binary merge tree for {len(nodes)} nodes...")
    
    # Build binary merge tree (more efficient than linear)
    current_level = list(nodes)
    ypos = base_ypos
    level = 0
    
    while len(current_level) > 1:
        next_level = []
        
        for i in range(0, len(current_level), 2):
            if i + 1 < len(current_level):
                # Merge pair (no inpanel parameter)
                merge = nuke.nodes.Merge2()
                merge['operation'].setValue(merge_mode)
                merge.setInput(0, current_level[i])
                merge.setInput(1, current_level[i + 1])
                merge.setXYpos(base_xpos + (i * 50), ypos)
                
                next_level.append(merge)
            else:
                # Odd one out, carry forward
                next_level.append(current_level[i])
        
        current_level = next_level
        ypos += 150
        level += 1
        print(f"  Merge level {level}: {len(next_level)} nodes")
    
    # Connect input to final merge
    final_merge = current_level[0]
    if input_node and final_merge.Class() == 'Merge2':
        # Add input as background (no inpanel parameter)
        input_merge = nuke.nodes.Merge2()
        input_merge['operation'].setValue(merge_mode)
        input_merge.setInput(0, input_node)
        input_merge.setInput(1, final_merge)
        input_merge.setXYpos(base_xpos - 100, ypos)
        
        # Color the final merge node
        input_merge['tile_color'].setValue(0x4fc3f7ff)  # Cyan color
        
        return input_merge
    
    # Color final merge even without input
    if final_merge.Class() == 'Merge2':
        final_merge['tile_color'].setValue(0x4fc3f7ff)  # Cyan color
    
    return final_merge

def layout_nodes_tree(nodes, base_xpos, base_ypos, horizontal_spacing=200, vertical_spacing=150):
    """
    Layout nodes in a balanced tree structure.
    
    Args:
        nodes: List of nodes to layout
        base_xpos: Starting x position
        base_ypos: Starting y position
        horizontal_spacing: Space between nodes horizontally
        vertical_spacing: Space between nodes vertically
    """
    if not nodes:
        return
    
    print(f"Laying out {len(nodes)} nodes in tree structure...")
    
    # Calculate tree layout
    nodes_per_row = max(1, int(len(nodes) ** 0.5))  # Roughly square layout
    
    for i, node in enumerate(nodes):
        row = i // nodes_per_row
        col = i % nodes_per_row
        
        # Center each row
        total_cols_in_row = min(nodes_per_row, len(nodes) - row * nodes_per_row)
        offset = (nodes_per_row - total_cols_in_row) * horizontal_spacing / 2
        
        xpos = base_xpos + (col * horizontal_spacing) + offset
        ypos = base_ypos + (row * vertical_spacing)
        
        node.setXYpos(int(xpos), int(ypos))
    
    print(f"  Arranged in {row + 1} rows")


def layout_nodes_column(nodes, base_xpos, base_ypos, vertical_spacing=150):
    """
    Layout nodes in a single vertical column.
    
    Args:
        nodes: List of nodes to layout
        base_xpos: Starting x position
        base_ypos: Starting y position
        vertical_spacing: Space between nodes vertically
    """
    if not nodes:
        return
    
    print(f"Laying out {len(nodes)} nodes in column...")
    
    for i, node in enumerate(nodes):
        node.setXYpos(base_xpos, base_ypos + (i * vertical_spacing))


def layout_nodes_grid(nodes, base_xpos, base_ypos, columns=5, horizontal_spacing=200, vertical_spacing=150):
    """
    Layout nodes in a fixed-width grid.
    
    Args:
        nodes: List of nodes to layout
        base_xpos: Starting x position
        base_ypos: Starting y position
        columns: Number of columns in grid
        horizontal_spacing: Space between nodes horizontally
        vertical_spacing: Space between nodes vertically
    """
    if not nodes:
        return
    
    print(f"Laying out {len(nodes)} nodes in {columns}-column grid...")
    
    for i, node in enumerate(nodes):
        row = i // columns
        col = i % columns
        
        xpos = base_xpos + (col * horizontal_spacing)
        ypos = base_ypos + (row * vertical_spacing)
        
        node.setXYpos(int(xpos), int(ypos))
    
    rows = (len(nodes) + columns - 1) // columns
    print(f"  Arranged in {rows} rows × {columns} columns")


def layout_merge_tree_vertical(merge_nodes, base_xpos, base_ypos, vertical_spacing=150):
    """
    Layout merge nodes vertically in their tree structure.
    
    Args:
        merge_nodes: List of merge nodes
        base_xpos: Starting x position
        base_ypos: Starting y position
        vertical_spacing: Space between merge levels
    """
    if not merge_nodes:
        return
    
    print(f"Laying out {len(merge_nodes)} merge nodes...")
    
    for i, node in enumerate(merge_nodes):
        node.setXYpos(base_xpos, base_ypos + (i * vertical_spacing))

def layout_nodes_l_shape(nodes, base_xpos, base_ypos, horizontal_spacing=200, vertical_spacing=150):
    """
    Layout nodes in an L-shape.
    First node at origin, rest go horizontal then vertical.
    
    Args:
        nodes: List of nodes to layout
        base_xpos: Starting x position
        base_ypos: Starting y position
        horizontal_spacing: Space between nodes horizontally
        vertical_spacing: Space between nodes vertically
    """
    if not nodes:
        return
    
    print(f"Laying out {len(nodes)} nodes in L-shape...")
    
    # Calculate how many go horizontal (roughly half)
    horizontal_count = max(1, len(nodes) // 2)
    
    for i, node in enumerate(nodes):
        if i < horizontal_count:
            # Horizontal leg of the L
            xpos = base_xpos + (i * horizontal_spacing)
            ypos = base_ypos
        else:
            # Vertical leg of the L (stays at last horizontal position)
            xpos = base_xpos + ((horizontal_count - 1) * horizontal_spacing)
            ypos = base_ypos + ((i - horizontal_count + 1) * vertical_spacing)
        
        node.setXYpos(int(xpos), int(ypos))
    
    print(f"  Arranged: {horizontal_count} horizontal, {len(nodes) - horizontal_count} vertical")

class RotoExploderPanel(QtWidgets.QWidget):
    """UI for analyzing and exploding Roto nodes - ARTIST FRIENDLY"""
    
    def __init__(self):
        super(RotoExploderPanel, self).__init__()
        
        self.setWindowTitle("🎨 Roto Exploder")
        self.setMinimumWidth(400)
        self.setMinimumHeight(500)
        
        # Set modern dark theme colors
        self.setStyleSheet("""
            QWidget {
                background-color: #2b2b2b;
                color: #e0e0e0;
                font-family: 'Segoe UI', Arial, sans-serif;
            }
            QGroupBox {
                border: 2px solid #404040;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 16px;
                font-weight: bold;
                color: #4fc3f7;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 8px;
            }
            QPushButton {
                background-color: #404040;
                border: none;
                border-radius: 6px;
                padding: 10px;
                font-weight: bold;
                color: #e0e0e0;
            }
            QPushButton:hover {
                background-color: #505050;
            }
            QPushButton:pressed {
                background-color: #606060;
            }
            QPushButton:disabled {
                background-color: #2b2b2b;
                color: #666666;
            }
            QLabel {
                color: #e0e0e0;
            }
            QTextEdit {
                background-color: #1e1e1e;
                border: 1px solid #404040;
                border-radius: 4px;
                padding: 8px;
                color: #e0e0e0;
            }
            QComboBox, QSpinBox {
                background-color: #353535;
                border: 1px solid #404040;
                border-radius: 4px;
                padding: 6px;
                color: #e0e0e0;
            }
            QComboBox:hover, QSpinBox:hover {
                border: 1px solid #4fc3f7;
            }
            QComboBox::drop-down {
                border: none;
            }
            QRadioButton {
                color: #e0e0e0;
                spacing: 8px;
            }
            QRadioButton::indicator {
                width: 18px;
                height: 18px;
            }
            QRadioButton::indicator:unchecked {
                background-color: #353535;
                border: 2px solid #404040;
                border-radius: 9px;
            }
            QRadioButton::indicator:checked {
                background-color: #4fc3f7;
                border: 2px solid #4fc3f7;
                border-radius: 9px;
            }
            QToolTip {
                background-color: #1e1e1e;
                color: #e0e0e0;
                border: 1px solid #4fc3f7;
                padding: 4px;
            }
        """)
        
        self.current_node = None
        self.stats = None
        
        self.setup_ui()
    
    def setup_ui(self):
            main_layout = QtWidgets.QVBoxLayout()
            main_layout.setSpacing(8)
            main_layout.setContentsMargins(12, 12, 12, 12)
            self.setLayout(main_layout)
            
            # ===== HEADER =====
            title = QtWidgets.QLabel("🎨 Roto Exploder")
            title.setStyleSheet("""
                font-size: 20px;
                font-weight: bold;
                color: #4fc3f7;
                padding: 4px;
            """)
            main_layout.addWidget(title)
            
            subtitle = QtWidgets.QLabel("Break apart dense roto nodes for better performance")
            subtitle.setStyleSheet("""
                font-size: 11px;
                color: #999;
                padding-left: 4px;
                padding-bottom: 4px;
            """)
            main_layout.addWidget(subtitle)

            main_layout.addWidget(subtitle)
            
            # ===== HOW TO USE (Expandable to right) =====
            howto_container = QtWidgets.QWidget()
            howto_main_layout = QtWidgets.QHBoxLayout()
            howto_main_layout.setContentsMargins(0, 0, 0, 0)
            howto_main_layout.setSpacing(8)
            howto_container.setLayout(howto_main_layout)
            
            # Left side - toggle button (vertical)
            howto_toggle = QtWidgets.QPushButton("How to Use ▶")
            howto_toggle.setCheckable(True)
            howto_toggle.setMaximumWidth(100)
            howto_toggle.setStyleSheet("""
                QPushButton {
                    background-color: #1e2a3d;
                    text-align: center;
                    padding: 8px;
                    border: none;
                    color: #4fc3f7;
                    font-size: 11px;
                    font-weight: bold;
                    border-radius: 4px;
                }
                QPushButton:hover {
                    background-color: #2a3a4d;
                    color: #6fd4ff;
                }
                QPushButton:checked {
                    background-color: #1e2a3d;
                }
            """)
            howto_toggle.clicked.connect(self.toggle_howto)
            howto_main_layout.addWidget(howto_toggle)
            
            # Right side - help content (hidden by default)
            self.howto_widget = QtWidgets.QLabel(
                "<b>Quick Start:</b><br>"
                "1. Select a Roto node<br>"
                "2. Click 'Analyze'<br>"
                "3. Choose mode & settings<br>"
                "4. Click 'EXPLODE ROTO!'<br><br>"
                
                "<b>💡 Tips:</b><br>"
                "• Dense vendor roto? Layer + L1-2<br>"
                "• Per-shape control? Shape mode<br>"
                "• Original is disabled, not deleted<br><br>"
                
                "<b>⚙️ Settings:</b><br>"
                "• Depth: How deep to explode<br>"
                "• Merge: Combine method (use 'over')<br>"
                "• Layout: Grid for many nodes<br>"
                "• Spacing: Node distance in DAG"
            )
            self.howto_widget.setWordWrap(True)
            self.howto_widget.setTextFormat(QtCore.Qt.RichText)
            self.howto_widget.setStyleSheet("""
                background-color: #1e2a3d;
                padding: 12px;
                border-radius: 6px;
                color: #d0d0d0;
                font-size: 10px;
                line-height: 140%;
            """)
            self.howto_widget.setVisible(False)
            self.howto_widget.setMinimumWidth(250)
            howto_main_layout.addWidget(self.howto_widget)
            
            main_layout.addWidget(howto_container)
            
            # ===== ANALYZE SECTION =====
            analyze_group = QtWidgets.QGroupBox("📊 Analyze")
            analyze_layout = QtWidgets.QVBoxLayout()
            analyze_layout.setSpacing(6)
            analyze_group.setLayout(analyze_layout)
            
            analyze_btn = QtWidgets.QPushButton("🔍 Analyze Selected Roto Node")
            analyze_btn.setMinimumHeight(36)
            analyze_btn.setStyleSheet("""
                QPushButton {
                    background-color: #4fc3f7;
                    color: #1e1e1e;
                    font-size: 13px;
                    padding: 8px;
                    font-weight: bold;
                }
                QPushButton:hover {
                    background-color: #6fd4ff;
                }
                QPushButton:pressed {
                    background-color: #29b6f6;
                }
            """)
            analyze_btn.clicked.connect(self.analyze_node)
            analyze_layout.addWidget(analyze_btn)
            
            # Stats display - resizable
            self.stats_text = QtWidgets.QTextEdit()
            self.stats_text.setReadOnly(True)
            self.stats_text.setFont(QtGui.QFont("Consolas", 9))
            self.stats_text.setMinimumHeight(60)  # ← Changed from setMaximumHeight
            self.stats_text.setSizePolicy(  # ← ADD THIS
                QtWidgets.QSizePolicy.Expanding,
                QtWidgets.QSizePolicy.Expanding
            )
            self.stats_text.setPlaceholderText("Results appear here...")
            analyze_layout.addWidget(self.stats_text)
            
            main_layout.addWidget(analyze_group)
            
            # ===== OPTIONS SECTION =====
            options_group = QtWidgets.QGroupBox("⚙️ Settings")
            options_layout = QtWidgets.QVBoxLayout()
            options_layout.setSpacing(8)
            options_group.setLayout(options_layout)
            
            # Mode selection - horizontal compact
            mode_container = QtWidgets.QWidget()
            mode_layout = QtWidgets.QHBoxLayout()
            mode_layout.setSpacing(8)
            mode_layout.setContentsMargins(0, 0, 0, 0)
            mode_container.setLayout(mode_layout)
            
            mode_label = QtWidgets.QLabel("Mode:")
            mode_layout.addWidget(mode_label)
            
            self.layer_radio = QtWidgets.QRadioButton("By Layer")
            self.layer_radio.setChecked(True)
            self.layer_radio.toggled.connect(self.on_mode_changed)
            self.layer_radio.setToolTip("One node per layer\nFaster • Organized")
            mode_layout.addWidget(self.layer_radio)
            
            self.shape_radio = QtWidgets.QRadioButton("By Shape")
            self.shape_radio.toggled.connect(self.on_mode_changed)
            self.shape_radio.setToolTip("One node per shape\nMaximum control")
            mode_layout.addWidget(self.shape_radio)
            
            mode_layout.addStretch()
            options_layout.addWidget(mode_container)
            
            # Compact grid for main options
            main_grid = QtWidgets.QGridLayout()
            main_grid.setSpacing(8)
            main_grid.setColumnStretch(1, 1)
            
            # Depth
            depth_label = QtWidgets.QLabel("Depth:")
            main_grid.addWidget(depth_label, 0, 0)
            self.depth_combo = QtWidgets.QComboBox()
            self.depth_combo.addItems(['All', 'L1', 'L1-2', 'L1-3'])
            self.depth_combo.setToolTip("All: Everything\nL1: Top level only\nL1-2: Top 2 levels")
            main_grid.addWidget(self.depth_combo, 0, 1)
            
            # Merge
            merge_label = QtWidgets.QLabel("Merge:")
            main_grid.addWidget(merge_label, 1, 0)
            self.merge_combo = QtWidgets.QComboBox()
            self.merge_combo.addItems(['over', 'plus', 'under'])
            main_grid.addWidget(self.merge_combo, 1, 1)
            
            # Layout
            layout_label = QtWidgets.QLabel("Layout:")
            main_grid.addWidget(layout_label, 2, 0)
            self.layout_combo = QtWidgets.QComboBox()
            self.layout_combo.addItems(['Grid', 'Column', 'Tree', 'L-Shape'])  # ← Added L-Shape
            main_grid.addWidget(self.layout_combo, 2, 1)

            options_layout.addLayout(main_grid)
            
            # Collapsible advanced section
            self.advanced_toggle = QtWidgets.QPushButton("▶ Advanced")
            self.advanced_toggle.setCheckable(True)
            self.advanced_toggle.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    text-align: left;
                    padding: 4px;
                    border: none;
                    color: #999;
                    font-size: 11px;
                }
                QPushButton:hover {
                    color: #4fc3f7;
                }
            """)
            self.advanced_toggle.clicked.connect(self.toggle_advanced)
            options_layout.addWidget(self.advanced_toggle)
            
            # Advanced options (hidden by default)
            self.advanced_widget = QtWidgets.QWidget()
            advanced_layout = QtWidgets.QGridLayout()
            advanced_layout.setSpacing(6)
            self.advanced_widget.setLayout(advanced_layout)
            
            spacing_label = QtWidgets.QLabel("Spacing:")
            advanced_layout.addWidget(spacing_label, 0, 0)
            self.spacing_spin = QtWidgets.QSpinBox()
            self.spacing_spin.setRange(50, 500)
            self.spacing_spin.setValue(150)
            self.spacing_spin.setSuffix(" px")
            advanced_layout.addWidget(self.spacing_spin, 0, 1)
            
            chunk_label = QtWidgets.QLabel("Chunk:")
            advanced_layout.addWidget(chunk_label, 1, 0)
            self.chunk_spin = QtWidgets.QSpinBox()
            self.chunk_spin.setRange(10, 200)
            self.chunk_spin.setValue(50)
            self.chunk_spin.setToolTip("Shape mode only")
            advanced_layout.addWidget(self.chunk_spin, 1, 1)
            
            self.advanced_widget.setVisible(False)
            options_layout.addWidget(self.advanced_widget)
            
            main_layout.addWidget(options_group)
            
            # ===== TIPS - Single line =====
            tip_label = QtWidgets.QLabel("💡 <b>Tip:</b> Dense roto? Try Layer mode with L1-2 depth")
            tip_label.setWordWrap(True)
            tip_label.setStyleSheet("""
                color: #ffb74d;
                padding: 6px;
                background-color: #3a2f1f;
                border-radius: 4px;
                font-size: 11px;
            """)
            main_layout.addWidget(tip_label)
            
            # ===== EXPLODE BUTTON =====
            self.explode_btn = QtWidgets.QPushButton("💥 EXPLODE ROTO!")
            self.explode_btn.setMinimumHeight(40)
            self.explode_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                               stop:0 #66bb6a, stop:1 #43a047);
                    color: white;
                    font-size: 14px;
                    padding: 10px;
                    font-weight: bold;
                    border-radius: 6px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                               stop:0 #81c784, stop:1 #66bb6a);
                }
                QPushButton:pressed {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                               stop:0 #43a047, stop:1 #2e7d32);
                }
                QPushButton:disabled {
                    background-color: #2b2b2b;
                    color: #666666;
                }
            """)
            self.explode_btn.clicked.connect(self.explode_roto)
            self.explode_btn.setEnabled(False)
            main_layout.addWidget(self.explode_btn)
            
            # ===== STATUS =====
            self.status_label = QtWidgets.QLabel("👆 Select Roto → Analyze → Explode")
            self.status_label.setStyleSheet("""
                background-color: #1e1e1e;
                color: #4fc3f7;
                padding: 8px;
                border-radius: 4px;
                font-size: 11px;
            """)
            self.status_label.setWordWrap(True)
            self.status_label.setAlignment(QtCore.Qt.AlignCenter)
            main_layout.addWidget(self.status_label)
            
            # ===== TECH NOTES (Collapsible) =====
            tech_toggle = QtWidgets.QPushButton("▶ Technical Info")
            tech_toggle.setCheckable(True)
            tech_toggle.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    text-align: left;
                    padding: 4px;
                    border: none;
                    color: #666;
                    font-size: 10px;
                }
                QPushButton:hover {
                    color: #999;
                }
            """)
            tech_toggle.clicked.connect(self.toggle_tech_notes)
            main_layout.addWidget(tech_toggle)
            
            self.tech_notes = QtWidgets.QLabel(
                "Performance: ~0.1s/node • Memory: Chunked • Merge: Binary tree<br>"
                "Output: Original disabled • Nuke 13-16+ • Viewers auto-paused"
            )
            self.tech_notes.setWordWrap(True)
            self.tech_notes.setStyleSheet("""
                background-color: #1a1a1a;
                padding: 6px;
                border-radius: 4px;
                color: #666;
                font-size: 9px;
            """)
            self.tech_notes.setVisible(False)
            main_layout.addWidget(self.tech_notes)

            # ===== CREDIT =====
            credit_label = QtWidgets.QLabel("Created by Marten Blumen")
            credit_label.setAlignment(QtCore.Qt.AlignCenter)
            credit_label.setStyleSheet("""
                color: #666;
                font-size: 9px;
                padding: 8px;
                font-style: italic;
            """)
            main_layout.addWidget(credit_label)
            
            main_layout.addStretch()
        

    def toggle_tech_notes(self, checked):
        """Show/hide technical notes"""
        self.tech_notes.setVisible(checked)
        sender = self.sender()
        if checked:
            sender.setText("▼ Technical Info")
        else:
            sender.setText("▶ Technical Info")
        
    def toggle_advanced(self, checked):  # ← ADD THIS METHOD
        """Show/hide advanced options"""
        self.advanced_widget.setVisible(checked)
        if checked:
            self.advanced_toggle.setText("▼ Advanced")
        else:
            self.advanced_toggle.setText("▶ Advanced")
    
    def toggle_howto(self, checked):
        """Show/hide how to use"""
        self.howto_widget.setVisible(checked)
        sender = self.sender()
        if checked:
            sender.setText("How to Use ◀")
            # Expand window width when opened
            current_width = self.width()
            if current_width < 700:
                self.resize(700, self.height())
        else:
            sender.setText("How to Use ▶")
    
    
    def on_mode_changed(self):
        is_layer = self.layer_radio.isChecked()
        self.depth_combo.setEnabled(is_layer)
        if not is_layer:
            self.status_label.setText("ℹ️ Shape mode selected - depth limit disabled")
            self.status_label.setStyleSheet("""
                background-color: #1e1e1e;
                color: #ffb74d;
                padding: 12px;
                border-radius: 6px;
                font-weight: bold;
            """)
    
    def analyze_node(self):
        try:
            node = nuke.selectedNode()
            if node.Class() not in ['Roto', 'RotoPaint']:
                self.status_label.setText("❌ Please select a Roto or RotoPaint node")
                self.status_label.setStyleSheet("""
                    background-color: #3d1e1e;
                    color: #ff6b6b;
                    padding: 12px;
                    border-radius: 6px;
                    font-weight: bold;
                """)
                return
            
            self.current_node = node
            self.stats = analyze_roto_structure(node)
            
            # Build colorful analysis
            lines = []
            lines.append(f"📦 <b>Node:</b> {node.name()}")
            lines.append(f"🎨 <b>Total Shapes:</b> {self.stats['total_shapes']}")
            lines.append(f"📍 <b>Total Points:</b> {self.stats['total_points']:,}")
            lines.append(f"📊 <b>Layer Depth:</b> {self.stats['max_depth']} levels")
            lines.append("")
            
            if self.layer_radio.isChecked():
                est = self._count_layers(self.stats['layers'][0])
                lines.append(f"<b style='color: #4fc3f7;'>Estimated Nodes (Layer mode): ~{est}</b>")
            else:
                lines.append(f"<b style='color: #4fc3f7;'>Estimated Nodes (Shape mode): ~{self.stats['total_shapes']}</b>")
            
            self.stats_text.setHtml("<br>".join(lines))
            self.explode_btn.setEnabled(True)
            
            self.status_label.setText("✅ Analysis complete! Ready to explode")
            self.status_label.setStyleSheet("""
                background-color: #1e3d1e;
                color: #66bb6a;
                padding: 12px;
                border-radius: 6px;
                font-weight: bold;
            """)
            
            print(f"✓ Analyzed {node.name()}: {self.stats['total_shapes']} shapes, {self.stats['total_points']:,} points")
            
        except Exception as e:
            error_msg = f"❌ Error: {str(e)}"
            self.status_label.setText(error_msg)
            self.status_label.setStyleSheet("""
                background-color: #3d1e1e;
                color: #ff6b6b;
                padding: 12px;
                border-radius: 6px;
                font-weight: bold;
            """)
            print(f"ERROR analyzing node: {e}")
            import traceback
            traceback.print_exc()
    
    def _count_layers(self, layer_info):
        count = 1 if layer_info['shapes'] else 0
        for sub in layer_info['sublayers']:
            count += self._count_layers(sub)
        return count
    
    def explode_roto(self):
        if not self.current_node:
            return
        
        mode = 'layer' if self.layer_radio.isChecked() else 'shape'
        merge_mode = self.merge_combo.currentText()
        spacing = self.spacing_spin.value()
        
        depth_text = self.depth_combo.currentText()
        if depth_text == 'All':
            max_depth = None
        elif depth_text == 'L1':
            max_depth = 1
        elif depth_text == 'L1-2':
            max_depth = 2
        elif depth_text == 'L1-3':
            max_depth = 3
        else:
            max_depth = None  # Fallback
        
        self.status_label.setText(f"⏳ Exploding in {mode} mode... Check Script Editor for progress")
        self.status_label.setStyleSheet("""
            background-color: #1e2a3d;
            color: #4fc3f7;
            padding: 12px;
            border-radius: 6px;
            font-weight: bold;
        """)
        
        # Force UI update
        QtWidgets.QApplication.processEvents()
        
        try:
            created = explode_roto_to_nodes(self.current_node, mode, merge_mode, spacing, max_depth)
            
            self.status_label.setText(f"🎉 Success! Created {len(created)} nodes - Original disabled")
            self.status_label.setStyleSheet("""
                background-color: #1e3d1e;
                color: #66bb6a;
                padding: 12px;
                border-radius: 6px;
                font-weight: bold;
            """)
            self.explode_btn.setEnabled(False)
            
        except Exception as e:
            error_msg = f"❌ Error during explosion: {str(e)}"
            self.status_label.setText(error_msg)
            self.status_label.setStyleSheet("""
                background-color: #3d1e1e;
                color: #ff6b6b;
                padding: 12px;
                border-radius: 6px;
                font-weight: bold;
            """)
            print(f"ERROR during explosion: {e}")
            import traceback
            traceback.print_exc()


def show_roto_exploder_panel():
    """Show the Roto Exploder panel"""
    global roto_exploder_instance
    
    try:
        if roto_exploder_instance:
            roto_exploder_instance.close()
    except:
        pass
    
    roto_exploder_instance = RotoExploderPanel()
    roto_exploder_instance.show()
    
    return roto_exploder_instance


# Register as dockable panel - simpler approach
def addPanel():
    """Create panel instance for docking"""
    return RotoExploderPanel()


# Try to add to pane menu
try:
    nukescripts.registerPanel(
        'com.martenblumen.rotoexploder',
        'Roto Exploder',
        'roto_exploder.addPanel'
    )
except Exception as e:
    print(f"Panel registration: {e}")


roto_exploder_instance = None

def get_combined_matrix(item):
    """
    Recursively multiply matrices of parent layers to get 
    the world transform of a shape.
    """
    matrix = nuke.math.Matrix4()
    matrix.makeIdentity()
    
    curr = item
    while curr is not None:
        if hasattr(curr, 'transform'):
            # Get the matrix from the layer's transform knob
            # Note: This is simplified; real world requires 
            # evaluating the transform at the current frame.
            knob = curr.transform
            m = knob.evaluate().matrix() 
            matrix = matrix * m
        curr = curr.parent()
        
    return matrix