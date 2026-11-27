import sys

print(f"Python: {sys.version}")

packages = ["networkx", "geopandas", "pyrosm", "osmnx", "shapely", "requests", "scipy", "numpy"]
for pkg in packages:
    try:
        mod = __import__(pkg)
        ver = getattr(mod, "__version__", "unknown")
        print(f"  {pkg}: {ver}")
    except ImportError as e:
        print(f"  {pkg}: NOT INSTALLED ({e})")
