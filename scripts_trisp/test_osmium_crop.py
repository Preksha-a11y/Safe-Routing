import osmium

class BoundingBoxCrop(osmium.SimpleHandler):
    def __init__(self, writer, minx, miny, maxx, maxy):
        super().__init__()
        self.writer = writer
        self.minx, self.miny, self.maxx, self.maxy = minx, miny, maxx, maxy
        self.nodes = set()
        self.count_nodes = 0
        self.count_ways = 0

    def node(self, n):
        lon = n.location.lon
        lat = n.location.lat
        if self.minx <= lon <= self.maxx and self.miny <= lat <= self.maxy:
            self.nodes.add(n.id)
            self.writer.add_node(n)
            self.count_nodes += 1

    def way(self, w):
        # Keep way if at least one node is inside bbox
        for n in w.nodes:
            if n.ref in self.nodes:
                self.writer.add_way(w)
                self.count_ways += 1
                break

    def relation(self, r):
        # We can pass through relations or skip
        pass

if __name__ == "__main__":
    import time
    t0 = time.time()
    writer = osmium.SimpleWriter("data/test_crop.osm.pbf")
    handler = BoundingBoxCrop(writer, 77.48, 12.85, 77.72, 13.08)
    # Apply with locations to get lat/lon on nodes
    handler.apply_file("data/southern-zone-261001.osm.pbf", locations=True)
    writer.close()
    print(f"Finished in {time.time()-t0:.1f}s: {handler.count_nodes:,} nodes, {handler.count_ways:,} ways")
