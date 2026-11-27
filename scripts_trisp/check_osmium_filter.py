import osmium

print("Available in osmium.filter:", [x for x in dir(osmium.filter) if not x.startswith("_")] if hasattr(osmium, "filter") else "No filter submodule")
