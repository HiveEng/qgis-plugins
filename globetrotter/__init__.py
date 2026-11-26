def classFactory(iface):
    from .plugin import GlobeTrotterPlugin
    return GlobeTrotterPlugin(iface)
