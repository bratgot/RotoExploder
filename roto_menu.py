import nuke

def show_exploder_panel():
    """Show the roto exploder panel"""
    from roto_exploder import show_roto_exploder_panel
    show_roto_exploder_panel()

def register_menu():
    """Register the menu command"""
    toolbar = nuke.menu('Nodes')
    toolbar.addCommand('Roto/Explode Roto Structure', show_exploder_panel, 'ctrl+shift+e')