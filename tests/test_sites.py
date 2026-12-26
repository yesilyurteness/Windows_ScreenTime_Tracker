import pytest

from app.analytics.categories import CategoryError
from app.analytics.sites import DEFAULT_SITES_PATH, build_site_map, load_sites, parse_sites

DEFAULTS, NO_PROBLEMS = load_sites(DEFAULT_SITES_PATH, None)
CHROME = " - Google Chrome"


def test_default_file_has_no_problems():
    assert NO_PROBLEMS == ()


# Formats measured on Windows 11 with Chrome. The page parts are made up.
@pytest.mark.parametrize(
    ("title", "site"),
    [
        ("YouTube", "YouTube"),
        ("(3) YouTube", "YouTube"),
        ("(12) A video | with a bar - YouTube", "YouTube"),
        ("Home / X", "X"),
        ("(2) Someone on X: \"a post\" / X", "X"),
        ("(5) Feed | LinkedIn", "LinkedIn"),
        ("ChatGPT", "ChatGPT"),
        ("Google Gemini", "Gemini"),
        ("A chat | Claude by Anthropic", "Claude"),
        ("Name (@name) • Instagram photos and videos", "Instagram"),
        ("Instagram", "Instagram"),
        ("(4) Facebook", "Facebook"),
        ("A post : r/python - Reddit", "Reddit"),
        ("Reddit - The heart of the internet", "Reddit"),
        ("A clip | TikTok", "TikTok"),
        ("Netflix", "Netflix"),
        ("Spotify - Web Player: Music for everyone", "Spotify"),  # Measured: nothing playing.
        ("Spotify", "Spotify"),
    ],
)
def test_every_default_site_is_recognized(title, site):
    assert DEFAULTS.site_of(title + CHROME) == site
    assert DEFAULTS.categories[site] in ("Social media", "AI", "Music", "Other")


def test_default_categories():
    social = {"YouTube", "X", "LinkedIn", "Instagram", "Facebook", "Reddit", "TikTok"}
    assert {name for name, cat in DEFAULTS.categories.items() if cat == "Social media"} == social
    assert {name for name, cat in DEFAULTS.categories.items() if cat == "AI"} == {
        "ChatGPT",
        "Gemini",
        "Claude",
    }
    assert DEFAULTS.categories["Netflix"] == "Other"  # Media was removed.
    assert DEFAULTS.categories["Spotify"] == "Music"


@pytest.mark.parametrize(
    "title",
    [
        "Yeni Sekme - Google Chrome",
        "ChatGPT - Google'da Ara - Google Chrome",  # A search is not the site.
        "Why YouTube - Google Chrome",
        "Box - Google Chrome",  # Ends with x, not with "/ X".
        "Spotifyish page - Google Chrome",
        "A song • An artist - Google Chrome",  # The Web Player while it plays.
        "YouTube",  # Without the browser's name it is not a page title.
        "",
    ],
)
def test_other_pages_have_no_site(title):
    assert DEFAULTS.site_of(title) is None


def test_case_does_not_matter():
    assert DEFAULTS.site_of("home / x - Google Chrome") == "X"


def test_profile_part_is_tried_only_when_asked():
    title = "Feed | LinkedIn - Work - Microsoft\u200b Edge"
    assert DEFAULTS.site_of(title, with_profile=True) == "LinkedIn"
    assert DEFAULTS.site_of(title) is None


def test_longer_pattern_wins():
    sites = build_site_map(
        {"Docs": ("Other", ["- Google Docs"]), "Google": ("Other", ["- Google"])}
    )
    assert sites.site_of("A file - Google Docs - Google Chrome") == "Docs"


def test_user_file_replaces_a_site_and_adds_one(tmp_path):
    user = tmp_path / "sites.yaml"
    user.write_text(
        "sites:\n"
        "  YouTube:\n    category: Music\n    titles: ['- YouTube']\n"
        "  Wiki:\n    category: Other\n    titles: ['- Wikipedia']\n",
        encoding="utf-8",
    )
    sites, problems = load_sites(DEFAULT_SITES_PATH, user)
    assert problems == ()
    assert sites.categories["YouTube"] == "Music"
    assert sites.site_of("Python - Wikipedia - Google Chrome") == "Wiki"
    assert sites.site_of("Home / X - Google Chrome") == "X"


def test_broken_user_file_is_ignored_with_a_problem(tmp_path):
    user = tmp_path / "sites.yaml"
    user.write_text("sites: [", encoding="utf-8")
    sites, problems = load_sites(DEFAULT_SITES_PATH, user)
    assert sites == DEFAULTS
    assert [(problem.file, problem.code) for problem in problems] == [
        ("sites.yaml", "not_yaml_in_line")
    ]


def test_empty_user_file_changes_nothing(tmp_path):
    user = tmp_path / "sites.yaml"
    user.write_text("# nothing\n", encoding="utf-8")
    assert load_sites(DEFAULT_SITES_PATH, user) == (DEFAULTS, ())


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (["a"], "no_sites_section"),
        ({"names": {}}, "unknown_sites_section"),
        ({"sites": ["a"]}, "no_entries"),
        ({"sites": {"A": "Social media"}}, "site_not_a_mapping"),
        ({"sites": {"A": {"category": "Games", "titles": ["- A"]}}}, "unknown_site_category"),
        ({"sites": {"A": {"category": "Music"}}}, "site_titles"),
        ({"sites": {"A": {"category": "Music", "titles": []}}}, "site_titles"),
        ({"sites": {"A": {"category": "Music", "titles": [" "]}}}, "site_titles"),
        ({"sites": {"A": {"category": "Music", "titles": "- A"}}}, "site_titles"),
    ],
)
def test_invalid_entries(raw, code):
    with pytest.raises(CategoryError) as error:
        parse_sites(raw)
    assert error.value.code == code


def test_old_category_name_is_accepted():
    entry = {"category": "Chat and AI", "titles": ["- Copilot"]}
    sites = parse_sites({"sites": {"Copilot": entry}})
    assert sites == {"Copilot": ("AI", ["- Copilot"])}


def test_pattern_at_the_start():
    sites = build_site_map({"Spotify": ("Music", ["Spotify -"])})
    assert sites.site_of("Spotify - Home - Google Chrome") == "Spotify"
    assert sites.site_of("Spotify - Google Chrome") == "Spotify"
    assert sites.site_of("Not Spotify - Google Chrome") is None


def test_media_is_an_unknown_site_category():
    entry = {"category": "Media", "titles": ["- Netflix"]}  # Media was removed in v1.1.
    with pytest.raises(CategoryError) as error:
        parse_sites({"sites": {"Netflix": entry}})
    assert error.value.code == "unknown_site_category"
