import osmium

writer = osmium.SimpleWriter("data/test_out.osm.pbf")
writer.close()
import os
print("Test PBF created:", os.path.exists("data/test_out.osm.pbf"), os.path.getsize("data/test_out.osm.pbf"))
os.remove("data/test_out.osm.pbf")
