from unittest.mock import patch

from scripts.demo_planning import main


def test_offline_planning_demo(capsys):
    with patch("requests.sessions.Session.request") as request:
        main()
        request.assert_not_called()

    output = capsys.readouterr().out
    assert "Unknown | Depends on irrigation or moisture" in output
    assert output.count("ask_followup") == 1
    assert "Rainfed | Outside the documented window" in output
    assert "Assured irrigation | Fits the documented sowing window" in output
    assert "CRIDA-PUNE-1.12-SORGHUM-RAINFED" in output
    assert "CRIDA-PUNE-1.12-SORGHUM-IRRIGATED" in output
