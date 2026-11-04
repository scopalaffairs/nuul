from models import engine
from routes.analytics.conversation_batch_management import _theme_filter
from sqlalchemy import text

EVIL = "x%' OR pg_sleep(30) IS NULL --"


def test_theme_text_never_reaches_the_sql():
    sql, params = _theme_filter(["dream", EVIL])
    assert sql == "AND (m.content ILIKE :theme0 OR m.content ILIKE :theme1)"
    assert params == {"theme0": "%dream%", "theme1": f"%{EVIL}%"}


def test_no_themes_means_no_filter():
    assert _theme_filter([]) == ("", {})


def test_the_filter_runs_as_plain_data_in_postgres():
    """If EVIL were spliced into the SQL this would sleep 30 s; bound, it is
    just a string that matches nothing."""
    sql, params = _theme_filter([EVIL])
    with engine.connect() as conn:
        count = conn.execute(
            text(f"SELECT COUNT(*) FROM messages m WHERE 1=1 {sql}"), params
        ).scalar()
    assert count == 0
