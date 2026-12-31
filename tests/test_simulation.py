from app.simulation import simulate

def test_simulation_is_reproducible_and_bounded():
    result=simulate(days=30,skus=2,retrain=False)
    assert result==simulate(days=30,skus=2,retrain=False)
    assert result["checkpoints"][-1]["day"]==30
    assert result["early_alerts"]>0

