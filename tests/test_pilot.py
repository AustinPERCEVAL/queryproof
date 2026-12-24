from kaggle_jobs.pilot import read_log


def test_read_log_finds_speed_memory_and_bad_losses():
    log = (
        "{'loss': '1.229', 'epoch': '0.5'}\n{'loss': 'nan', 'epoch': '1'}\n"
        "{'train_runtime': '1158', 'train_samples_per_second': '0.414'}\npeak GPU memory: 1.68 GiB"
    )
    assert read_log(log) == {
        "samples_per_second": 0.414,
        "peak_gib": 1.68,
        "losses": ["1.229", "nan"],
        "slow_fallback": False,
    }
    assert read_log("Killed")["samples_per_second"] is None
