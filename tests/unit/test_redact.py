from pathlib import Path

from benchmark.reader import read_log
from benchmark.redact import redact


def test_redacts_ua_token_but_preserves_none() -> None:
    assert redact("ua_token=None", redact_paths=True, home=None, hostname=None) == (
        "ua_token=None"
    )
    assert redact("ua_token='abc'", redact_paths=True, home=None, hostname=None) == (
        "ua_token='<redacted>'"
    )


def test_preserves_none_followed_by_punctuation() -> None:
    text = "ua_token=None, pro=None)"

    assert redact(text, redact_paths=True, home=None, hostname=None) == text


def test_redacts_quoted_generic_secret_with_spaces() -> None:
    result = redact(
        "password='my secret value'",
        redact_paths=True,
        home=None,
        hostname=None,
    )

    assert result == "password=<redacted>"


def test_read_log_preserves_none_in_fixture(sample_log_path: Path) -> None:
    lines, _ = read_log(sample_log_path)
    line = next(line for line in lines if line.number == 11)

    assert "ua_token=None," in line.raw
    assert "pro=None," in line.raw


def test_redacts_proxy_credentials() -> None:
    result = redact(
        "http_proxy='http://u:p@proxy:3128'",
        redact_paths=True,
        home=None,
        hostname=None,
    )

    assert result == "http_proxy='<redacted>'"


def test_redacts_paths_and_hostname() -> None:
    assert (
        redact(
            "/home/claudio/mysnaps on builder.example",
            redact_paths=True,
            home="/home/claudio",
            hostname="builder.example",
        )
        == "~/mysnaps on <host>"
    )
    assert (
        redact(
            "/home/claudio/mysnaps",
            redact_paths=True,
            home=None,
            hostname=None,
        )
        == "/home/<user>/mysnaps"
    )


def test_paths_can_be_preserved_while_secrets_are_redacted() -> None:
    result = redact(
        "/home/claudio password=secret",
        redact_paths=False,
        home="/home/claudio",
        hostname=None,
    )

    assert result == "/home/claudio password=<redacted>"


def test_read_log_redacts_raw_and_message(tmp_path: Path) -> None:
    path = tmp_path / "sample.log"
    path.write_text(
        "2026-12-02 09:16:51.667 password=secret path=/home/claudio\n",
        encoding="utf-8",
    )

    lines, _ = read_log(path)

    assert lines[0].raw.endswith("password=<redacted> path=/home/<user>")
    assert lines[0].message == "password=<redacted> path=/home/<user>"
