from app.workers.daily_forecast_job import accuracy
from app.workers.trainer_worker import passes_gate

def test_accuracy_and_gate():
    assert accuracy([10,20],[8,22],[12,19]) == (4/30,2,0.5)
    assert passes_gate(.1,.9,(.2,.88))
    assert not passes_gate(.3,.9,(.2,.9))
    assert not passes_gate(.1,1,(.2,.9))

