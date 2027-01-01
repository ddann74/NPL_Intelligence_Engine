import os

# Most tests use the built-in sample lines. Tests of the real behaviour remove this again.
os.environ["NPL_SAMPLE_MODE"] = "1"
os.environ["SOFASCORE_DIR"] = os.path.join(os.path.dirname(__file__), "no-such-folder")
