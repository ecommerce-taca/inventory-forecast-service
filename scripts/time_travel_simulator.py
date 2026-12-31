import argparse
import json
from app.simulation import simulate

if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--days",type=int,default=90)
    parser.add_argument("--skus",type=int,default=30)
    parser.add_argument("--no-retrain",action="store_true")
    args=parser.parse_args()
    print(json.dumps(simulate(args.days,args.skus,retrain=not args.no_retrain),indent=2))

