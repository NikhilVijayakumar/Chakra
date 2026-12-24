"""Command table: (group, command) -> handler(ctx, request) -> data."""
from __future__ import annotations

from . import plotplace, plotregistry, __version__, appevents, commandapproval, runjob, audittrail, reportaudit, sourcemap, sources, brainstorming, briefs, change, appfeatures, appregistry, attendance, audit, auth, benchmarks, bundle, delivery, dhi, dhihr, dhifinance, dhiforecast, dhireview, dhichat, dhiboard, dhiplan, dhiknow, dhiteam, services, stores, apprepos, catalog, knowlayers, knowgraph, knowgraphbuild, knowteam, harnessdefaults, plotbuild, plotdocs, plotflow, plotguide, plotknowledge, plotlibrary, plotanalysis, plotenrich, plottemplatemd, plotdomains, plotv2api, plotrefresh, plotdrift, plotissues, plotpatch, plotgraph, plotlink, plottemplates, plotstores, knowgraphaudit, knowdata, knowfiles, knowflow, knowplan, knowhealth, knowanalyse, knowaudit, knowtemplate, gaps, orders, studiochat, dhiproposal, dhipublish, employeework, dhicompanies, dhiexternal, dhipeople, dhitelegram, dhiwatch, execution, handover, policy, proposal, review, evolve, graph, graph_analysis, ask, flows, insight, googleuser, hr, lmstudio, localmode, messages, planning, plotbench, portraits, publishingoptions, prefs, profile, projects, porting, quarantine, sheets, smriti, qa, story, studio, studiodocs, reviewpoints, studioprojects, sync, virtual, workflows, writes
from .errors import ChakraError
from .settings import KEYS, SECRET_KEYS

API_VERSION = 4


def version(ctx, req):
    return {"version": __version__, "apiVersion": API_VERSION}


def doctor(ctx, req):
    ok_sa, msg_sa = sheets.service_account_status(ctx.settings.get("service_account_path"))
    try:
        ctx.db.execute("SELECT 1")
        sq = (True, "cache database open")
    except Exception:
        sq = (False, "cache database cannot be opened")
    mail = ctx.mailer
    configured = getattr(mail, "configured", lambda: True)()
    sid = bool(ctx.settings.get("spreadsheet_id"))
    checks = [("sqlite", *sq), ("google_credentials", ok_sa, msg_sa),
              ("email", configured, "email provider configured" if configured else "agentmail_api_key / agentmail_inbox_id not set"),
              ("sheet_config", sid, "spreadsheet_id set" if sid else "spreadsheet_id is not set")]
    if localmode.login_off():  # nothing of the company is needed without sign-in
        checks = [c for c in checks if c[0] == "sqlite"]
    return {"checks": [{"id": i, "ok": o, "message": m} for i, o, m in checks]}


def config_get(ctx, req):
    key = req.get("key")
    if key not in KEYS:
        raise ChakraError("invalid_request", "unknown config key")
    v = ctx.settings.get(key)
    return {"isSet": v is not None} if key in SECRET_KEYS else {"value": v, "isSet": v is not None}


def config_set(ctx, req):
    key = req.get("key")
    if key not in KEYS or "value" not in req:
        raise ChakraError("invalid_request", "unknown config key or missing value")
    ctx.settings.set(key, req["value"])
    return {"updated": True}


COMMANDS = {
    ("meta", "version"): version, ("meta", "doctor"): doctor,
    ("auth", "login"): auth.login, ("auth", "validate-email"): auth.validate_email,
    ("auth", "otp-send"): auth.otp_send, ("auth", "otp-verify"): auth.otp_verify,
    ("auth", "reset-password"): auth.reset_password,
    ("sync", "run"): sync.run, ("sync", "status"): sync.status, ("sync", "clear"): sync.clear,
    ("app", "info"): appfeatures.info, ("app", "list"): appfeatures.list_for_user, ("app", "can"): appfeatures.can,
    ("content", "get"): appfeatures.content_get,
    ("content", "create"): writes.create, ("content", "update"): writes.update, ("content", "delete"): writes.delete,
    ("quarantine", "list"): quarantine.list_, ("quarantine", "count"): quarantine.count,
    ("quarantine", "reject"): quarantine.reject, ("quarantine", "accept-sheets"): quarantine.accept_sheets,
    ("quarantine", "apply-local"): quarantine.apply_local, ("quarantine", "fix"): quarantine.fix,
    ("quarantine", "delete-record"): quarantine.delete_record, ("quarantine", "scan"): quarantine.scan,
    ("attendance", "get"): attendance.get, ("attendance", "set"): attendance.set_,
    ("attendance", "status"): attendance.status, ("attendance", "sync"): attendance.sync, ("attendance", "init-year"): attendance.init_year,
    ("google", "status"): googleuser.status, ("google", "signin"): googleuser.signin, ("google", "signout"): googleuser.signout,
    **projects.COMMANDS, **sources.COMMANDS, **sourcemap.COMMANDS,
    **localmode.COMMANDS, **publishingoptions.COMMANDS, **flows.COMMANDS, **insight.COMMANDS, **dhi.COMMANDS, **dhireview.COMMANDS, **dhiforecast.COMMANDS, **dhifinance.COMMANDS, **dhihr.COMMANDS, **dhicompanies.COMMANDS, **dhiexternal.COMMANDS, **dhipeople.COMMANDS, **dhitelegram.COMMANDS, **dhiwatch.COMMANDS, **smriti.COMMANDS, **dhichat.COMMANDS, **dhiboard.COMMANDS, **dhipublish.COMMANDS, **dhiplan.COMMANDS, **dhiknow.COMMANDS, **dhiteam.COMMANDS, **services.COMMANDS, **stores.COMMANDS, **knowdata.COMMANDS, **knowfiles.COMMANDS, **knowplan.COMMANDS, **apprepos.COMMANDS, **catalog.COMMANDS, **knowlayers.COMMANDS, **knowgraph.COMMANDS, **knowgraphbuild.COMMANDS, **knowteam.COMMANDS, **plotdocs.COMMANDS, **plotlink.COMMANDS, **knowgraphaudit.COMMANDS, **knowflow.COMMANDS, **knowhealth.COMMANDS, **knowanalyse.COMMANDS, **knowaudit.COMMANDS, **knowtemplate.COMMANDS, **gaps.COMMANDS, **orders.COMMANDS, **employeework.COMMANDS, **dhiproposal.DHI_COMMANDS, **handover.COMMANDS, **policy.COMMANDS, **proposal.COMMANDS, **review.COMMANDS, **evolve.COMMANDS, **graph.COMMANDS, **graph_analysis.COMMANDS, **ask.COMMANDS, **change.COMMANDS,  # Dhi keeps its own database and checks the person itself
    # AI employee projects only (Riddhi): refused for company projects
    ("project", "plan-list"): studioprojects.plan_list, ("project", "milestone-save"): studioprojects.milestone_save,
    ("project", "item-save"): studioprojects.item_save, ("project", "epic-save"): studioprojects.epic_save,
    **{k: studio.scoped(v) for k, v in brainstorming.COMMANDS.items()},
    # every studio command runs confined to the calling app's own studio (the CLI on this machine, with no app, is unconfined)
    **{k: studio.scoped(v) for k, v in {**commandapproval.COMMANDS, **runjob.COMMANDS, **plotstores.COMMANDS, **plotgraph.COMMANDS, **plotregistry.COMMANDS, **plotplace.COMMANDS, **plotanalysis.COMMANDS, **plotenrich.COMMANDS, **plottemplatemd.COMMANDS, **plotv2api.COMMANDS, **plotissues.COMMANDS, **plotpatch.COMMANDS, **plotdomains.COMMANDS, **plottemplates.COMMANDS, **appevents.COMMANDS, **plotbuild.COMMANDS, **plotguide.COMMANDS, **plotknowledge.COMMANDS, **plotlibrary.COMMANDS, **plotrefresh.COMMANDS, **plotdrift.COMMANDS, **harnessdefaults.COMMANDS, **plotflow.COMMANDS, **studio.COMMANDS, **studioprojects.COMMANDS, **reviewpoints.COMMANDS, **studiodocs.COMMANDS, **profile.COMMANDS, **qa.COMMANDS, **audittrail.COMMANDS, **reportaudit.COMMANDS, **audit.COMMANDS, **execution.COMMANDS, **hr.COMMANDS, **porting.COMMANDS, **workflows.COMMANDS, **briefs.COMMANDS, **lmstudio.COMMANDS, **portraits.COMMANDS, **story.COMMANDS, **bundle.COMMANDS, **planning.COMMANDS, **messages.COMMANDS, **studiochat.COMMANDS, **delivery.COMMANDS, **benchmarks.COMMANDS, **plotbench.COMMANDS, **dhiproposal.COMMANDS}.items()},
    ("config", "get"): config_get, ("config", "set"): config_set,
    ("prefs", "get"): prefs.get, ("prefs", "set"): prefs.set_,
    ("registry", "app-list"): appregistry.app_list, ("registry", "app-register"): appregistry.app_register, ("registry", "app-set-cli"): appregistry.app_set_cli,
    ("registry", "data-get"): appregistry.data_get, ("registry", "data-set"): appregistry.data_set,
    ("registry", "external-list"): appregistry.external_list, ("registry", "external-save"): appregistry.external_save,
    ("registry", "external-remove"): appregistry.external_remove,
}
# a tool inside Riddhi (CHAKRA_DATA_SOURCE=virtual) gets the same operations answered from the virtual workforce
COMMANDS = {k: virtual.wrap(k, v) for k, v in COMMANDS.items()}
