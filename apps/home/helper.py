import copy
import math
from datetime import datetime

from flask import request

from apps import db
from apps.algorithms.models import Projects, ProjectMenu, ProjectLogs
from apps.authentication.models import Users
from apps.api.models import Survey
import ast


def get_survey_details(project_uuid, user_id):
    if project_uuid:
        survey_details_obj = db.session.query(Survey).filter(Survey.proj_uuid == project_uuid).filter(Survey.created_by == user_id).first()
        if survey_details_obj:
            survey_details = survey_details_obj.as_dict()
        else:
            survey_details = {}
        return survey_details, survey_details_obj

def get_project_details(project_uuid, user_id):
    if project_uuid:

        project_details_obj = db.session.query(Projects).filter(
            Projects.uuid == project_uuid).first()

        if project_details_obj:
            project_details = project_details_obj.as_dict()
        else:
            project_details = {}

        return project_details, project_details_obj


def update_general_settings(data, project_details_obj):
    if project_details_obj:
        gen_settings = copy.deepcopy(project_details_obj.general_settings)
        gen_settings.update(data)

        if not project_details_obj.general_settings.get('team_members'):  # Add owner as team member for the first time
            user_id = int(project_details_obj.created_by)
            u = db.session.query(Users).filter(Users.id == user_id).first()
            current_user = {'id': u.id, 'displayname': u.displayname, 'email': u.email}
            gen_settings['team_members'] = [current_user]
        project_details_obj.general_settings = gen_settings
        project_details_obj.modified_on = datetime.now()
        db.session.commit()

def delete_general_settings_team_members(data, project_details_obj):  # data: member_id
    if project_details_obj:
        gen_settings = copy.deepcopy(project_details_obj.general_settings)

        if gen_settings.get('team_members'):
            existing_team_members = gen_settings['team_members']
            updated_team_members = [t for t in existing_team_members if str(t['id']) != str(data)]
            gen_settings['team_members'] = updated_team_members
        project_details_obj.general_settings = gen_settings
        project_details_obj.modified_on = datetime.now()
        db.session.commit()

def update_general_settings_team_members(data, project_details_obj):  # data: email
    if project_details_obj:
        gen_settings = copy.deepcopy(project_details_obj.general_settings)

        user = db.session.query(Users).filter(Users.email == data).first()
        new_team_member = {'email': data, 'displayname': user.displayname, 'id': user.id}

        if gen_settings.get('team_members'):
            existing_team_members = gen_settings['team_members']
            if not any(t['email'] == data for t in existing_team_members):
                existing_team_members.append(new_team_member)
            gen_settings['team_members'] = existing_team_members
        project_details_obj.general_settings = gen_settings
        project_details_obj.modified_on = datetime.now()
        db.session.commit()

def update_intervention_settings(data, project_details_obj):
    if project_details_obj:
        settings = copy.deepcopy(project_details_obj.intervention_settings)
        settings.update(data)
        project_details_obj.intervention_settings = settings
        project_details_obj.modified_on = datetime.now()
        db.session.commit()


# Warning thresholds for the allowed range of a standardized variable (mean about 0, SD about 1).
# includes/range_check.html repeats these numbers and the messages for the browser: keep them in step.
RANGE_NARROW_LIMIT = 1.0  # warn when min > -1 or max < 1: about 1 in 6 values falls beyond each of ±1
RANGE_WIDE_LIMIT = 5.0    # warn when min < -5 or max > 5: the variable is probably not standardized


def _finite_number(value):
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def validate_standardized_range(min_val, max_val):
    """Check the minimum and maximum allowed values of the proximal outcome or a continuous covariate.

    Returns (errors, warnings). Each is {"min": [...], "max": [...]}: the messages to show under
    the minimum and under the maximum. A message about both (min must be below max) goes under
    the maximum. Errors block saving; warnings do not. The algorithm rescales data by these bounds
    (ThompsonSampling.min_max_states_reward), so min must be strictly below max, and a
    standardized variable's range must include its mean, about 0.
    """
    errors = {"min": [], "max": []}
    warnings = {"min": [], "max": []}
    lo, hi = _finite_number(min_val), _finite_number(max_val)
    if lo is None:
        errors["min"].append("Enter a number.")
    if hi is None:
        errors["max"].append("Enter a number.")
    if lo is None or hi is None:
        return errors, warnings
    if lo >= hi:
        errors["max"].append("The maximum must be greater than the minimum.")
        return errors, warnings
    if lo > 0:
        errors["min"].append("The minimum must be 0 or below: a standardized variable has a mean near 0.")
    if hi < 0:
        errors["max"].append("The maximum must be 0 or above: a standardized variable has a mean near 0.")
    if errors["min"] or errors["max"]:
        return errors, warnings

    if lo > -RANGE_NARROW_LIMIT:
        warnings["min"].append("A minimum above -1 may reject valid data: about 1 in 6 standardized values falls below -1.")
    if hi < RANGE_NARROW_LIMIT:
        warnings["max"].append("A maximum below 1 may reject valid data: about 1 in 6 standardized values falls above 1.")
    if lo < -RANGE_WIDE_LIMIT:
        warnings["min"].append("A minimum this far below 0 usually means the variable is not standardized. "
                               "Check the mean and SD you used.")
    if hi > RANGE_WIDE_LIMIT:
        warnings["max"].append("A maximum this far above 0 usually means the variable is not standardized. "
                               "Check the mean and SD you used.")
    return errors, warnings


def update_model_settings(data, project_details_obj):
    if project_details_obj:
        settings = copy.deepcopy(project_details_obj.model_settings)
        settings.update(data)
        project_details_obj.model_settings = settings
        project_details_obj.modified_on = datetime.now()
        db.session.commit()


def update_covariates_settings(data, project_details_obj, cov_id=None):
    cov_vars = {}
    current_time = datetime.now().isoformat()
    if project_details_obj:
        settings = copy.deepcopy(project_details_obj.covariates)
        if settings.get(cov_id): # Do not update created_on when updating covariate settings
            settings[cov_id].update(data)
        elif data:
            cov_vars[cov_id] = data
            cov_vars[cov_id]['created_on'] = current_time
            settings.update(cov_vars)
        if settings:
            project_details_obj.covariates = settings
            project_details_obj.modified_on = datetime.now()
            db.session.commit()


def add_menu(user_id, project_uuid, page_url):
    if not db.session.query(ProjectMenu).filter(ProjectMenu.created_by == user_id).filter(
            ProjectMenu.page_url == page_url).first():
        ProjectMenu(created_by=user_id, project_uuid=project_uuid, page_url=request.path).save()


def get_project_menu_pages(user_id, project_uuid):
    result = []
    all_pages = db.session.query(ProjectMenu).filter(ProjectMenu.created_by == user_id).filter(
        ProjectMenu.project_uuid == project_uuid).all()
    for ap in all_pages:
        result.append(ap.page_url)
    return result

def get_all_users(user_id):
    result = []
    all_users = db.session.query(Users).filter(Users.id != user_id).all()
    for u in all_users:
        user = {}
        user['displayname'] = u.displayname
        user['email'] = u.email
        result.append(user)
    return result

def add_project_logs(project_uuid, details, page_name, timestamp, created_by):
    ProjectLogs(project_uuid=project_uuid, 
                details=details,
                page_name=page_name,
                timestamp=timestamp,
                created_by=created_by).save()
