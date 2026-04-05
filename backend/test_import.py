try:
    from tigergraph import TigerGraphConnection
    print("TigerGraph imported successfully")
except ImportError as e:
    print(f"Import failed: {e}")
