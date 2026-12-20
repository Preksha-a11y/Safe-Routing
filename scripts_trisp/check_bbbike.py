import pyrosm

try:
    print("Available cities in pyrosm:", pyrosm.data.available["cities"][:20])
    print("Is Bangalore in cities?", "bangalore" in [c.lower() for c in pyrosm.data.available["cities"]])
    print("Is Bengaluru in cities?", "bengaluru" in [c.lower() for c in pyrosm.data.available["cities"]])
except Exception as e:
    print("Error:", e)
