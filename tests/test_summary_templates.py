"""Render checks for the pieces shared by the summary pages and the Configuration Summary:
includes/settings_summaries.html (the settings summaries) and includes/cost_table.html
(the delivery-probability table, locked at the saved cost on the Configuration Summary),
and includes/prior_influence.html (the prior-influence panels on the Configuration Summary).
"""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from apps.home.delivery_probability import build_cost_table
from apps.home.prior_influence import build_prior_influence

TEMPLATES = Path(__file__).resolve().parent.parent / "apps" / "templates"
env = Environment(loader=FileSystemLoader(str(TEMPLATES)))

SS = "{% import 'includes/settings_summaries.html' as ss %}"

COVS = {
    "a": {"covariate_name": "Location", "tailoring_variable": "yes", "covariate_type": "Binary",
          "created_on": "2026-01-01", "covariate_min_val": "0", "covariate_max_val": "1",
          "main_effect_prior_mean": "0.05", "main_effect_prior_standard_deviation": "0.3",
          "interaction_coefficient_prior_mean": "0.1",
          "interaction_coefficient_prior_standard_deviation": "0.2"},
    "b": {"covariate_name": "Prev steps", "tailoring_variable": "no", "created_on": "2026-01-02",
          "main_effect_prior_mean": "0", "main_effect_prior_standard_deviation": "1"},
}
MODEL = {"intercept_prior_mean": "0", "intercept_prior_standard_deviation": "1",
         "treatment_prior_mean": "0.2", "treatment_prior_standard_deviation": "0.5",
         "error_scale": "1.5", "error_degree_of_freedom": "5", "intervention_cost": "0.2"}
INTERVENTION = {"intervention_option_a": "Walking nudge", "intervention_option_b": "No nudge",
                "intervention_probability_lower_bound": "0.1",
                "intervention_probability_upper_bound": "0.9",
                "decision_point_frequency": "4", "decision_point_frequency_time": "Day"}


def render(source, **ctx):
    return env.from_string(source).render(**ctx)


def test_general_summary():
    html = render(SS + "{{ ss.general(gs, members, me, 'u1') }}",
                  gs={"project_name": "Steps study"},
                  members=[{"displayname": "Ann", "email": "ann@x.org"},
                           {"displayname": "Bo", "email": "bo@x.org"}],
                  me="ann@x.org")
    assert "Steps study" in html
    assert 'ro-you">You' in html and "Bo (bo@x.org)" in html
    assert "/projects/settings/team_members/u1" in html
    assert "Not chosen" in html  # no personalization method yet


def test_intervention_summary():
    html = render(SS + "{{ ss.intervention(s, 'u1') }}", s=INTERVENTION)
    assert "Walking nudge" in html and "No nudge" in html
    assert "4 times per day" in html


def test_model_summary_lists_covariates_and_cost():
    html = render(SS + "{{ ss.model(s, covs, 'u1') }}", s=MODEL, covs=COVS)
    for text in ("Location", "Prev steps", "Covariates Interaction Effect", "Intervention cost",
                 "/model/settings/intervention_cost/u1"):
        assert text in html
    # Only the tailoring covariate gets an interaction row
    interaction = html.split("Covariates Interaction Effect")[1].split("<section")[0]
    assert "Location" in interaction and "Prev steps" not in interaction


def test_model_summary_without_covariates():
    html = render(SS + "{{ ss.model({}, {}, 'u1') }}")
    assert "No covariates defined" in html
    assert "No tailoring covariates" in html


def table_html(project, cost):
    ct = build_cost_table(project, "u1", cost)
    return render("{% include 'includes/cost_table.html' %}", cost_table=ct, project_uuid="u1"), ct


def test_table_shows_probabilities_at_the_given_cost():
    project = {"covariates": COVS, "model_settings": MODEL, "intervention_settings": INTERVENTION}
    html, ct = table_html(project, "0.2")
    assert 'id="cost-table"' in html
    assert len(ct["rows"]) == 2  # Location is binary: 0 and 1
    for row in ct["rows"]:
        assert "%.2f" % row["prob"] in html


def test_missing_settings_are_linked():
    project = {"covariates": {}, "model_settings": {}, "intervention_settings": {}}
    html, _ = table_html(project, None)
    assert "The following settings are missing. Click on them to edit" in html
    # One link per settings page, even when several of its settings are missing
    assert html.count('href="/model/settings/main_error/u1"') == 1
    assert html.count('href="/model/settings/main_treatment_effect/u1"') == 1
    assert "Main Treatment Effect</a>: prior mean, standard deviation" in html



def influence_html(project):
    pi = build_prior_influence(project, "u1")
    html = render("{% include 'includes/prior_influence.html' %}", prior_influence=pi,
                  project_uuid="u1", config={"ASSETS_ROOT": "/static/assets"})
    return html, pi


def test_prior_influence_panels_render():
    project = {"covariates": COVS, "model_settings": MODEL, "intervention_settings": INTERVENTION}
    html, pi = influence_html(project)
    assert not pi["missing"]
    for key in ("alpha", "beta", "error"):
        assert f'data-panel="{key}"' in html
    # One shared x-axis label; each panel gets the same y-axis label
    assert html.count('data-xlabel="Accumulated observations"') == 1
    assert 'data-ylabel="Prior mean weight"' in html
    assert 'id="pi-data"' in html and "/static/assets/js/prior_influence.js" in html
    # Review questions in the guidance box
    assert "As you review the plots, consider the following questions:" in html
    assert html.count('<li>', html.index('class="pi-questions"')) >= 3
    # One plain-language note under the plots: an approximation, not results; what counts are
    assert "<b>Note</b>: These curves are an approximation" in html
    assert "not results from your study" in html
    assert "Counts refer to accumulated" in html


def test_prior_influence_json_is_safe_in_a_script_tag():
    covs = {"x": dict(COVS["a"], covariate_name="</script><b>x</b>")}
    project = {"covariates": covs, "model_settings": MODEL, "intervention_settings": INTERVENTION}
    html, _ = influence_html(project)
    data = html.split('id="pi-data">')[1].split("</script>")[0]
    assert "<" not in data  # tojson escapes <, so a covariate name cannot close the tag


def test_prior_influence_missing_settings_are_linked():
    project = {"covariates": {}, "model_settings": {}, "intervention_settings": {}}
    html, _ = influence_html(project)
    assert "The following settings are missing. Click on them to edit" in html
    assert html.count('href="/model/settings/main_error/u1"') == 1
    assert 'href="/model/settings/intercept/u1"' in html
    assert 'id="pi-data"' not in html and "prior_influence.js" not in html
    assert "These curves are an approximation" not in html  # no curves, so no note about them
