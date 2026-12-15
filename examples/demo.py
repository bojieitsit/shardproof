import argparse

from pytest_shardproof.demo import demo

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run all three Shardproof scenarios.")
    parser.add_argument(
        "--xdist", action="store_true", help="Use two workers per shard."
    )
    raise SystemExit(demo(full=True, xdist=parser.parse_args().xdist))
