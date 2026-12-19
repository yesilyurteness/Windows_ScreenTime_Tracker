import pytest

from app.dashboard.settings import FILE_NAME, Settings, load_settings, save_settings


def test_defaults_without_a_file(tmp_path):
    assert load_settings(tmp_path) == Settings("en", "light")


def test_round_trip_creates_the_folder(tmp_path):
    folder = tmp_path / "data"
    save_settings(folder, Settings("tr", "dark"))
    assert load_settings(folder) == Settings("tr", "dark")
    assert [file.name for file in folder.iterdir()] == [FILE_NAME]


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"[]", b"null", b"\xff\xfe", b'{"language": "de", "theme": 5}', b'{"theme": []}'],
)
def test_damaged_file_gives_defaults(tmp_path, content):
    (tmp_path / FILE_NAME).write_bytes(content)
    assert load_settings(tmp_path) == Settings()


def test_valid_values_survive_next_to_invalid_ones(tmp_path):
    (tmp_path / FILE_NAME).write_text('{"language": "tr", "theme": "pink"}')
    assert load_settings(tmp_path) == Settings("tr", "light")
