import io
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import check_catalog


@pytest.mark.parametrize("suffix", ["policy", "binding", "member"])
def test_google_iam_types_use_shared_page(
    monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    def open_page(url: str, timeout: int) -> io.BytesIO:
        if url.endswith("/compute_instance_iam.html.markdown"):
            return io.BytesIO(
                b"google_compute_instance_iam_policy google_compute_instance_iam_binding "
                b"google_compute_instance_iam_member"
            )
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)

    monkeypatch.setattr(check_catalog.urllib.request, "urlopen", open_page)
    assert check_catalog.is_documented(f"google_compute_instance_iam_{suffix}")
    assert not check_catalog.is_documented("google_compute_instance_iam")
    assert not check_catalog.is_documented("google_compute_instance_iam_members")


def test_missing_type_on_shared_page_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def open_page(url: str, timeout: int) -> io.BytesIO:
        if url.endswith("/compute_instance_iam.html.markdown"):
            return io.BytesIO(b"google_compute_instance_iam_member_extra")
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)

    monkeypatch.setattr(check_catalog.urllib.request, "urlopen", open_page)
    assert not check_catalog.is_documented("google_compute_instance_iam_member")


def test_shared_page_is_checked_after_unrelated_direct_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def open_page(url: str, timeout: int) -> io.BytesIO:
        if url.endswith("/compute_instance_iam_member.html.markdown"):
            return io.BytesIO(b"unrelated documentation")
        if url.endswith("/compute_instance_iam.html.markdown"):
            return io.BytesIO(b"google_compute_instance_iam_member")
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)

    monkeypatch.setattr(check_catalog.urllib.request, "urlopen", open_page)
    assert check_catalog.is_documented("google_compute_instance_iam_member")


def test_provider_errors_are_not_treated_as_missing_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def open_page(url: str, timeout: int) -> io.BytesIO:
        raise urllib.error.HTTPError(url, 503, "unavailable", {}, None)

    monkeypatch.setattr(check_catalog.urllib.request, "urlopen", open_page)
    with pytest.raises(urllib.error.HTTPError):
        check_catalog.is_documented("google_compute_instance_iam_member")
