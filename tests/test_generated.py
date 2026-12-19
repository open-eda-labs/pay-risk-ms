import filecmp
import subprocess
import sys

from conftest import ROOT

GENERATED = "pay_risk_ms/gen/risk/v1"


def test_generated_code_matches_contract(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-m",
            "grpc_tools.protoc",
            "-Ipay_risk_ms/gen=contract/proto",
            f"--python_out={tmp_path}",
            f"--grpc_python_out={tmp_path}",
            "contract/proto/risk/v1/risk.proto",
        ],
        cwd=ROOT,
        check=True,
    )
    names = ["risk_pb2.py", "risk_pb2_grpc.py"]
    _, mismatch, errors = filecmp.cmpfiles(
        tmp_path / GENERATED, ROOT / "src" / GENERATED, names, shallow=False
    )
    assert (mismatch, errors) == ([], [])
