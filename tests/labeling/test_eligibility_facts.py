import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools/labeling"))
from eligibility_facts import form  # noqa: E402


def test_annotation_forms_match_the_analyzer_boundary():
    assert form("\"hasAuthority('bas:org:query')\"") == "literal single role/authority"
    assert form("\"hasRole('ROLE_ADMIN')\"") == "literal single role/authority"
    assert form("\"hasAnyAuthority('a', 'b')\"") == "literal any-of roles/authorities"
    assert form('"hasRole(@roles.OWNER_ADMIN)"') == "bean reference (@bean...)"
    assert form('"@el.check()"') == "bean reference (@bean...)"
    assert form("\"#oauth2.hasScope('server')\"").startswith("SpEL")
    assert (
        form('"hasAuthority(\\"" + AuthoritiesConstants.ADMIN + "\\")"')
        == "constant or concatenation"
    )
    assert form("\"hasRole('A') or hasRole('B')\"") == "combined expression"
