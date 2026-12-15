import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from next_analysis import trajectory_features


def test_partial_progress_and_public_green_stay_separate():
    t={"solved":False,"steps":[
        dict(probe=dict(fixed=2,f2p=4),ok=True,observation="pytest exit 0\n",changed=[]),
        dict(probe=dict(fixed=0,f2p=4),ok=True,observation="pytest exit 1\n",changed=["src/a.py"])]}
    assert trajectory_features(t)==dict(solved=0,ever_fixed=1,max_f2p=.5,public_green=1,edits=1,attempts=2)


def test_no_edit_is_not_misclassified_as_partial():
    t={"solved":False,"steps":[dict(ok=False,observation="",changed=[])]}
    assert trajectory_features(t)==dict(solved=0,ever_fixed=0,max_f2p=0.,public_green=0,edits=0,attempts=0)
