from pathlib import Path

from app.jd_parse import profile_from_text
from app.pii import strip_pii

FX = Path(__file__).parent / "fixtures"


def test_emails_phones_links_removed_years_kept():
    text = ("Contact jane.doe@acme.com or +44 20 7946 0958, apply at https://acme.example/jobs. "
            "Requires 5+ years, 2019-2024 experience, salary 80000.")
    out, counts = strip_pii(text)
    assert "jane.doe" not in out and "7946" not in out and "acme.example" not in out
    assert "5+ years" in out and "2019-2024" in out
    assert counts == {"emails": 1, "phones": 1, "urls": 1}


def test_pii_never_reaches_the_model(fake):
    jd = (FX / "jd_senior_data_engineer.txt").read_text() + "\nRecruiter: sam@example.com, +1 415 555 0199"
    sent = {}
    orig = fake.chat_json

    def spy(model, system, user, **kw):
        sent["user"] = user
        return orig(model, system, user, **kw)

    fake.chat_json = spy
    _, warnings = profile_from_text(jd, client=fake, use_llm=True)
    assert "sam@example.com" not in sent["user"] and "555 0199" not in sent["user"]
    assert any("Removed personal data" in w for w in warnings)
