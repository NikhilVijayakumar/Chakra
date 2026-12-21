"""NaradaSutra's studio workflows, as deep as KathaSutra's plot flows: each stage lists narrow specialist tasks (an aspect each); narada_studio_seed.py adds the lead's review,
the QA specialist of each aspect (measure, genre benchmark, in-depth review) and the QA lead's sign-off per stage, and a person decides at the end.

A step is (role, stage, title, objective, output [, True = a person does it] [, "aspect" = the aspect whose QA specialist checks it; default: the role]).
Level A (the division): W1, W2, D2, D3 and the product teams' M?1 to M?3 (narada_products_seed.py). Creating the plans themselves (common creative plan, division publishing and marketing plan) is not a workflow: those plans are already set. Level B (inside a project): W3 to W9.
"""
from __future__ import annotations

H = True
SRC = "Give the source address and the date read for every claim; a claim from memory is marked unverified, never presented as current."
CITE_NOTES = ("Write only from the NOTES of the step 'Read sources' (each note is a fact with its source id and the exact words it comes from). Cite every claim with its source id in square brackets, "
              "like [S2], and end the section with the sources you cited: id, title, address, date read. A claim that no note supports is written 'unverified' and is never stated as fact. "
              "Never use a source that is not in the notes, and never invent a quote, a figure or a source.")
UNK = "Unknown stays unknown; say what you could not find."
NOSPOIL = "Never reveal the twist, culprit or ending."

CITE = ("Cite every factual claim with a number [n] and end the section with its numbered source list: title, address, date read, and the line that supports the claim. "
        "A claim without a source is written 'unverified' and is never stated as fact. Never invent a source, a quote or a figure.")
FOCUS = ("Genre focus, used to change the subsections and nothing else. Action-crime thriller: the types of crime (heist, organised crime, smuggling, kidnapping, terror plot, corruption, vigilante justice), how each is planned and run, weapons, tactics and institutions. "
         "Psychological thriller: psychological crime and abuse (gaslighting, coercive control, stalking, manipulation, impersonation, identity fraud, serial offending), the unreliable detail, clinical terms and what is accurate. "
         "Romantic drama: the kinds of relationship and dramatic relation (forbidden, class or family divide, second chance, long distance, rivals to lovers, loss), the obstacle and the chemistry. "
         "Romantic thriller: the thriller elements inside a romance (honey trap, betrayal, blackmail, obsession, double life, deception), where love and danger meet.")
BEST = ("Best fit for the audience", ["Options ranked for the target audience", "Evidence for the ranking", "What is only a hypothesis"])

# Report templates: the main headings with their subsections. One template serves every genre; the outline step adapts the subsections to the genre (FOCUS).
TEMPLATES = {
    "audience": [("Who the audience is", ["Age and life stage", "Language and region", "Platforms and how they find stories", "What they pay for"]),
                 ("What they like and leave for", ["Praised", "Disliked", "Quotes, short and attributed"]),
                 ("Comparable works", ["What each promised", "How it was received", "What was different about those that worked"]),
                 ("Craft details they expect", ["Details that matter to this genre", "Where each shows in marketing"]), BEST],
    "guide": [("Definition and boundaries", ["What the genre promises", "What it is not", "Neighbouring genres and where the line is"]),
              ("Terminology", ["Glossary of genre terms", "Professional terms (legal, police, medical, psychological) and their accurate use", "Terms to avoid"]),
              ("Story elements and tropes", ["Plot devices", "Kinds of reversal (named by type, never a spoiler)", "Pacing beats and set pieces"]),
              ("Sensitivities and limits", ["Content and rating limits", "Real cases and people never to copy", "Cultural and legal care in India and abroad"])],
    "types": [("Catalogue of types", ["Types of crime, pressure or relationship for this genre", "How the types differ", "Which are common and which are rare"]),
              ("How each type works", ["Steps in order", "Motives", "People and roles involved", "Tools, weapons or methods"]),
              ("Accuracy and detail", ["What is realistic", "What fiction changes and why", "Details worth adding"]),
              BEST],
    "character": [("Role and place in the story", ["Role and goal", "Starting point and arc", "Relation to the other leads"]),
                  ("Traits and flaws", ["Core traits", "Flaws", "Habits and tells"]),
                  ("Skills, means and weapons", ["Skills and limits", "Means and allies", "Weapons or methods, if any"]),
                  ("Moral complexity", ["Where on the scale from clean to dark", "What they will and will not do", "The cost of their choices"]),
                  ("Scale and reach", ["Personal, local, city, national or global", "Who is affected"]), BEST],
    "graph": [("Cast and roles", ["Protagonist", "Antagonist", "Story and sub characters"]),
              ("Relationships", ["Each pair: who, to whom, kind, tension, secret", "Power and loyalty shifts"]),
              ("The graph", ["Nodes and edges as a list", "A Mermaid diagram of the same graph"]), BEST],
    "emotion": [("Emotional promise of the genre", ["What the audience should feel", "What would break the promise"]),
                ("Emotional graph of the story", ["Act by act: the audience's emotion and its intensity from 0 to 10, as a table", "Turning points"]),
                ("Character emotional arcs", ["Protagonist", "Antagonist", "Story and sub characters"]), BEST],
    "craft": [("Action and conflict", ["Stealth or open action", "What characters fight with", "How the conflict is shaped"]),
              ("Tone", ["Dark to light", "Pace"]), ("Endings", ["Ending tones liked", "Ending tones that feel cheated"]), BEST],
    "setting": [("Look and period", ["How leads and the world are described to this audience", "Period"]),
                ("Places and geolocation", ["Settings that sell", "Geolocation of each"]), BEST],
    "target": [("Segments", ["Age, language, country and region", "Platforms and how they find stories", "Size of each group"]),
               ("Geolocation", ["Where each segment lives", "What changes by place"]), BEST],
    "playbook": [("Core idea", ["What the central device of this genre is", "Why it works on the audience, at story level"]),
                 ("Phases in story order", ["Each phase", "What the reader or viewer sees", "What the other characters notice"]),
                 ("Targets and leverage", ["Kinds of target or victim", "What the villain or the pursuer uses"]),
                 ("Signs, counters and how stories resolve it", ["Warning signs", "How leads break the pattern", "Endings it allows"]),
                 ("Limits", ["Content warnings", "Kept at story level: no instructions that would work against a real person"])],
    "structure": [("Story structure for the genre", ["The hero's journey stage by stage, applied to the genre", "Acts and beats", "Where the genre's reversals fall"]),
                  ("Pacing", ["Pace per act", "Set pieces"]), ("Scenes, settings and backstory", ["Scene types", "Setting bible fields", "Backstory of the leads"]),
                  ("Subplots and style", ["Subplots the genre uses", "Voice and point of view", "What changes between novel, comics, film, game and audio"])],
    "profile": [("Segments", ["Label, age, gender, region", "Weight: share of the audience, all weights add to 100", "Goals", "Preferred content style"]),
                ("Content presets", ["General engagement", "Audio promotion", "Novel or product promotion"]),
                ("Sizing and evidence", ["How each weight was derived", "What is only a hypothesis"]), BEST],
    "demography": [("Age groups", ["Each age band with its share of this genre's audience", "What each band comes for"]),
                   ("Gender", ["Share by gender", "What each group looks for and rejects in this genre"]),
                   ("Place and language", ["Countries and regions, urban and non-urban", "Languages, dubbing and subtitle needs"]),
                   ("Life and income", ["Education, work and life stage", "Income and what they spend on stories"]), ("Evidence", ["Source, date and sample of each figure", "What is only a hypothesis"])],
    "habits": [("Formats", ["Which of novel, comics, film, game, audio and audiobook this audience uses and how often", "What they pay for and what they get free"]),
               ("Platforms and channels", ["Where they find, read, watch, listen and talk about the genre", "Social channels that work for this genre"]),
               ("When and how", ["Time of day, binge or serial, device", "Length and pace they accept"]), ("Comparable work", ["The most followed titles in the genre and what drew the audience (no spoilers)"])],
    "pubplatform": [("Platforms", ["Each publishing platform for this product and genre", "What it is for: format, length, rating"]),
                    ("Audience and reach", ["Audience size and where it is (countries, India)", "Fit with this genre's audience segments", "How comparable works in this genre did there"]),
                    ("Money and terms", ["Fees, revenue share, payout route to India", "Exclusivity and release windows"]),
                    ("Rules that bind", ["Adult-content and rating rules", "AI disclosure and bans"]), ("Recommendation", ["Primary platforms in order, with the reason", "What would change the order"])],
    "reachplatform": [("Platforms", ["Each social or discovery platform for this genre"]),
                      ("Audience and reach", ["Audience size and region", "Which segments of this genre's audience are there", "What reaches them: formats and hooks that worked for comparable work"]),
                      ("Rules and risks", ["Promotion rules and limits", "Availability by country", "Adult-content handling"]), ("Recommendation", ["Reach platforms in order", "What to post, how often, and what it costs in team time"])],
    "supportplatform": [("Support options", ["Tips, membership, crowdfunding, direct sale: each option for this genre"]),
                        ("Audience and fit", ["Who pays for this genre and how much", "What comparable creators offer"]),
                        ("Money and terms", ["Fees, payout route to India, tax", "Adult-content and AI rules of each"]), ("What the studio can deliver", ["Monthly deliverables the team can keep up", "Never rewards for ratings"]),
                        ("Recommendation", ["Support options in order", "What would change the order"])],
    "alignment": [("Genre vibes", ["Label and weight", "Goals", "Preferred style"]),
                  ("Alignment per content type", ["General engagement", "Audio promotion", "Novel promotion"]), ("What to avoid", ["Per vibe, what breaks the promise"])],
    "topics": [("Topics to avoid", ["Each topic", "Why: audience, platform, law or rating", "Source"]),
               ("Rules", ["Never generate", "Flag and discard", "Allowed only with a warning", "Fiction-only exceptions"]),
               ("Differences by genre and audience", ["What the genre needs in the story but not in marketing", "What changes by region"])],
    "words": [("Position", ["The genre is for adults: profanity and harsh speech in a character's voice are allowed", "What the language rules are for: groups attacked, extremism, real people, platform rules"]),
              ("Categories", ["Slurs against a group, by category (never list the slurs in the story files)", "Dehumanising terms", "Calls to violence", "Extremist code and symbols", "Terms the platforms and advertising codes ban in marketing even when the story may keep them"]),
              ("Context rules", ["What a character may say that narration may not", "Words allowed in the story but not in marketing", "Words that are a problem only in combination"]),
              ("Sources", ["Platform policies", "Advertising code and law", "Date read"])],
    "product": [("What the product is", ["Forms and lengths", "Who makes it and who uses it", "How it differs from the neighbouring products"]),
                ("Publishing and money", ["Channels and formats", "Typical prices, fees and payouts to India", "Exclusivity and release windows"]),
                ("Rights and AI rules", ["Ownership of each part", "AI disclosure and bans by channel"]), ("What the audience of this product expects", ["Length, pace and price", "What makes it leave"])],
    "making": [("Stages of making", ["Stages in order", "What each stage gives the next"]), ("Roles, tools and files", ["Roles", "Tools and formats", "Files a release needs"]),
               ("Time and cost", ["Time per stage for a small studio", "Cost per stage in India"]), ("Craft rules of the medium", ["What works", "Common mistakes", "Quality checks"]),
               ("What a plot must give this product", ["What it keeps", "What it may change"])],
    "audit": [("Inventory", ["Each document: name, date, who wrote it, how old", "What is missing against the section's needs"]),
              ("Currency", ["Documents older than 180 days", "Sources that changed since the document was written"]),
              ("Sources", ["Claims with no citation", "Citations not supported or unreachable (from the source check)"]),
              ("Completeness", ["Template headings missing or thin", "What the genre or product needs that no document covers"]),
              ("Consistency", ["Documents that contradict each other", "Conflicts with the content rules and the locked creative direction"]),
              ("Renewal plan", ["Per document: keep, update, replace or retire, with the reason", "Which research workflow renews it (A1, F1, K1 or P1), for which genre or product, in what order", "Priority"])],
    "compare": [("Choices compared", ["Each locked creative choice next to the research", "Matches, partly matches, conflicts"]),
                ("Evidence", ["Per choice: the finding, source and date"]),
                ("Creative team comments", ["Comment of the creative strategist per conflict"]),
                ("What the owner must know", ["How serious each conflict is", "What each side costs"])],
    "decide": [("Conflicts and decisions", ["Each conflict", "Options and their cost", "Recommended option"]),
               ("Creative team comments", ["Comment of the creative strategist on each recommendation"]), ("Open decisions", ["What the owner must still decide"])],
    "market": [("Audience and promise", ["Audience", "Promise", "Hook"]), ("Keep and avoid", ["Keep", "Avoid"]),
               ("Evidence or hypothesis", ["Each choice tied to a source or marked a hypothesis"]), ("Creative team comments", ["Comment of the creative strategist"])],
}


TEMPLATES["refresh"] = [("What changed", ["Each section kept, changed or dropped, with the source and date that decided it", "What the sources no longer support"]),
                        ("The updated document", ["The whole document, every unchanged section kept as it was", "Changed passages cite their sources"]),
                        ("Still unverified", ["Claims no source could confirm", "What to check next time"])]
PER_STEP = 4  # headings one writing step covers
UPDATE = "If an earlier version of this report exists, update it: keep what its sources still support, change what changed, and say what changed and when."
CHECKING_STEP = lambda role, what: (role, "Evidence", f"Check what exists: {what}", f"List the earlier versions of the {what} held for this genre with their dates. Mark what is older than 180 days, what a source has changed since, and what is missing. " + UNK, "List with dates, what to keep and what to refresh.", "Evidence audit")  # noqa: E731


def report(name, key, role, aspect, stage="Evidence", about="", machine="", sourced=True):
    """The steps that write one report: collect and read its sources (code), the writing in steps of PER_STEP headings (one step when it fits), the assembly, and the citation check (code)."""
    heads = TEMPLATES[key]
    outline = ("; ".join(f"{h} ({', '.join(s)})" for h, s in heads))
    question = f"What do reliable, current sources establish for the {name} report of the genre in the project input? {about}".strip()
    steps = [] if not sourced else [("Source Verifier", stage, f"Collect sources: {name}", f"Research question: {question}\nSearch: {about[:80]}", "The sources kept for this report.", "Source check"),
             ("Source Verifier", stage, f"Read sources: {name}", f"Research question: {question}\nTopics: {'; '.join(h for h, _ in heads)}", "The notes: facts with their source and exact words, by topic.", "Source check"),
             ]
    # ponytail: one writing step per PER_STEP headings, no outline step (the template headings are in the objective); a report that fits one step is written and assembled in one call.
    #           Raise PER_STEP for stronger models, lower it if a small local model cuts the report off.
    parts = [heads[i:i + PER_STEP] for i in range(0, len(heads), PER_STEP)]
    rules = f"{CITE_NOTES if sourced else CITE} {UNK} {UPDATE} {about}"
    outline = "; ".join(f"{h} ({', '.join(s)})" for h, s in heads)
    fmt = f" End with one fenced json block, the same data in this shape for the tools that read it: {machine}" if machine else ""
    join = "one title, a short summary first, then the sections in the template's order, then one numbered source list; mark any claim with no source id 'unverified' and list it under 'Open points'."
    if len(parts) == 1:
        steps.append((role, stage, f"Assemble: {name}", f"Write the whole {name} report as one Markdown document: {join} Template (the headings stay; change subsections only where the genre of the project input needs it): {outline}. {FOCUS} {rules}" + fmt,
                      f"The {name} report in Markdown: summary, sections, source list, open points.", aspect))
    else:
        for n, part in enumerate(parts, 1):
            steps.append((role, stage, f"Section: {name} - part {n}", f"Write only these sections of the {name} report, in this order, each with its subsections: " + "; ".join(f"'{h}' ({', '.join(s)})" for h, s in part)
                          + f". Stay inside them; other steps write the rest. {FOCUS} {rules}", f"Markdown: the sections {', '.join(h for h, _ in part)} with the sources cited.", aspect))
        steps.append(("Report Editor", stage, f"Assemble: {name}", f"Join the parts in the template's order into one Markdown report: {join} Check every heading of the template is present. Do not rewrite the sections." + fmt,
                      f"The {name} report in Markdown: summary, sections, source list, open points.", "Report assembly"))
    if sourced:
        steps.append(("Source Verifier", stage, f"Check sources: {name}", "Code checks the assembled report against the kept sources: every cited source opened, every quote in its page, every heading and table present.", "The errors and warnings found.", "Source check"))
    return steps


PLAN = [("Project Manager", "Plan", "Plan the epics and stories", "From the project input and the workflow, write the epics (one per report) and the stories under each, in the order the data needs, with the team lead each affects. "
         "Name what each story takes from an earlier one.", "Epics and stories in Markdown.", "Delivery plan"),
        ("Requirements Analyst", "Plan", "Write the acceptance of each story", "For each story write what the finished work must contain: the template headings, the sources it needs and how a person will check it. Mark what the genre changes.",
         "Acceptance per story.", "Delivery plan"),
        ("Scrum Master", "Plan", "Break the stories into tasks with the team leads", "With the leads of the teams the stories affect, split each story into tasks for the specialists, in order, and note what could block them.", "Tasks per story.", "Delivery plan")]


# which workflow's reports the next one reads: the order the research runs in. The seed writes it into each workflow's description as "After: R1, R2."
STANDALONE = {"P1", "U1", "U2"}  # not part of a genre's order: the seed writes "Standalone." into its description
AFTER = {
    "A1": ["R1"], "F1": ["R1"], "R2": ["R1", "K1"], "R3": ["R2", "A1", "F1"],
    "W2": ["R3"], "D2": ["R3"], "D3": ["W2", "D2"], "W12": ["W2", "D2", "A1"],
    "W3": ["R3"], "W4": ["W3", "W2"], "W5": ["W4"], "W6": ["W5"],
    "W7": ["W4"], "W8": ["R3"], "W10": ["W4", "D2"], "W11": ["W10"], "W9": ["W6", "W7"],
}

FLOWS = [
    # ---------------------------------------------------------------- level A: division
    ("K1", "Direction", "generate", "Genre knowledge research", "The genre. This is the knowledge the plot choices (R2) rest on: what the genre is, its terms, and the types of crime, pressure or relationship it is made of. A person writing a lead or a villain needs it first.", [
        *PLAN,
        CHECKING_STEP("Genre Knowledge Researcher", "genre knowledge reports"),
        *report("Genre guide", "guide", "Genre Knowledge Researcher", "Genre guide"),
        *report("Types catalogue", "types", "Genre Knowledge Researcher", "Types catalogue"),
        *report("Genre playbook and villain's methods", "playbook", "Genre Knowledge Researcher", "Playbook", about="The central device of the genre and how the villain or pursuer works it (action-crime: the operation; psychological: the manipulation pattern; romantic drama: the courtship and the obstacle; romantic thriller: the honey trap and the betrayal). Write for fiction, at story level. " + NOSPOIL),
        *report("Structure and craft guide", "structure", "Genre Knowledge Researcher", "Structure and craft"),
        ("Direction Product Owner", "Approval", "Approve the genre knowledge", "A person reads the reports and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("R1", "Direction", "generate", "Genre and product audience research", "The product type (novel, comics, short film, full film, game, audio or audiobook) and any owner limits. The creative data (direction, guideline) already exists and is not rewritten here.", [
        ("Audience Research Analyst", "Evidence", "Check what research exists and how old it is", "List the research already held for this genre and product with its date. Mark what is older than 180 days, what is missing and what the owner's limits make irrelevant. " + UNK, "Research list with dates, gaps and what to refresh.", "Evidence audit"),
        *report("Genre and audience", "audience", "Audience Research Analyst", "Audience"),
        ("Direction Product Owner", "Approval", "Approve the genre research", "A person reads the report and the QA verdict and accepts it or sends it back.", "Approved or reasons.", H)]),
    ("A1", "Direction", "generate", "Audience profile", "The genre and the approved genre research (R1). This is the audience data of that one genre, read by the creative direction and the marketing of every product: who the segments are and how big, their age, gender, place and income, the formats and platforms they use, and how each content type fits the genre. Reference files from other projects are not sources. There are no brand goals here: the owner sets them.", [
        CHECKING_STEP("Audience Research Analyst", "audience profile, demography, habits and genre alignment"),
        *report("Audience profile", "profile", "Audience Research Analyst", "Audience profile"),
        *report("Demography and place", "demography", "Audience Research Analyst", "Demography"),
        *report("Platforms and habits", "habits", "Audience Research Analyst", "Habits"),
        *report("Genre alignment guidelines", "alignment", "Audience Research Analyst", "Genre alignment"),
        ("Direction Product Owner", "Approval", "Approve the audience data", "A person reads the reports and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("P1", "Direction", "generate", "Product knowledge research", "The product (novel, comics, film, game, music or audiobook) in the project input. This is what the product is and how it is made, the same for every genre; the genre only changes the examples.", [
        CHECKING_STEP("Product Knowledge Researcher", "product knowledge reports"),
        *report("Product guide", "product", "Product Knowledge Researcher", "Product guide"),
        *report("Making guide", "making", "Product Knowledge Researcher", "Making guide"),
        ("Direction Product Owner", "Approval", "Approve the product knowledge", "A person reads the reports and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("U1", "Direction", "audit", "Knowledge audit and renewal plan", "The section (target audience, content rules, product knowledge or genre knowledge), the genre or product, and the list of its documents with their dates, in the project input. Nothing is rewritten here: the audit finds what is stale, unsourced, missing or contradictory and plans the renewal; the research workflows then renew it.", [
        ("Knowledge Auditor", "Evidence", "Check what exists: the documents in scope", "From the list in the project input and the knowledge store, list every document in scope with its date and author. Mark what is older than 180 days and what is missing against what the section needs. " + UNK, "Document list with dates, age and gaps.", "Knowledge audit"),
        *report("Knowledge audit", "audit", "Knowledge Auditor", "Knowledge audit", about="Audit the documents of the scope in the project input. Do not rewrite or repair any of them; say what is wrong and where. " + NOSPOIL,
                sourced=False, machine='{"issues":[{"document":"document name, or the gap","kind":"stale | unsourced | missing | conflict","severity":"high | medium | low","what":"the problem in one sentence","action":"update | replace | retire | add","workflow":"U2 to update or replace one existing document (cheap: one short run per document); A1 | F1 | K1 | P1 only to add what is missing (a whole new report)"}]}. One row for every issue found, none left out, none merged; severity high when a decision or a release rests on it'),
        ("Direction Product Owner", "Approval", "Approve the renewal plan", "A person reads the audit and the QA verdict and approves which documents are renewed, in what order, or sends the plan back.", "Approved or reasons.", H)]),
    ("U2", "Direction", "generate", "Knowledge refresh", "One stored knowledge document (its name, genre or product, section and full text) and what is wrong with it, in the project input. Refresh only that document: re-check its claims against current sources, keep what still holds, change what changed. Use this instead of the whole research workflow (K1, A1, F1, P1) to renew a document; those add what is missing.", [
        *report("Document", "refresh", "Knowledge Auditor", "Refresh", about="Take the document and its problems from the project input. Re-check every claim that is older than 180 days or was flagged; keep a section whose sources still support it word for word. " + NOSPOIL),
        ("Direction Product Owner", "Approval", "Approve the refreshed document", "A person reads the changes and the QA verdict and accepts the document or sends it back.", "Approved or reasons.", H)]),
    ("F1", "Direction", "generate", "Forbidden topics and words research", "The genre, the genre research (R1) and the audience regions. This is the content-rule data the writing and the marketing of every product are filtered by: what the audience, the platforms, the advertising code and the law do not allow, and what the genre may keep in the story but not in marketing. Every genre of the studio is for adults and mature audiences: strong language, violence, crime and adult themes are allowed, so this is not a children's-content list. The rules exist to stop extremism, to stop a story blaming a religion, gender, ethnicity, nationality, caste, sexuality, disability or profession, to protect real people, and to meet platform and law. Describe slurs by category and never list them.", [
        CHECKING_STEP("Content Rules Researcher", "forbidden topics and words"),
        *report("Forbidden topics", "topics", "Content Rules Researcher", "Forbidden topics"),
        *report("Forbidden words", "words", "Content Rules Researcher", "Forbidden words"),
        ("Direction Product Owner", "Approval", "Approve the content rules", "A person reads the reports and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("R2", "Direction", "generate", "Plot choices research", "The genre, the genre knowledge (K1) and the genre audience research (R1). The plot is the first story: every novel, comic, film, game and audio product is built from it, so the choices researched here are the ones all of them keep. No real person, brand or title is named as a model.", [
        *PLAN,
        *report("Protagonist", "character", "Character Researcher", "Protagonist", about="The lead: a man, a woman or both, how skilled at the start, how they stand in the world, whether romantic orientation matters to this audience and how it is usually written. " + NOSPOIL),
        *report("Antagonist", "character", "Character Researcher", "Antagonist", about="The villain and the crime or pressure: type, scale and reach, skill, how clean or grey. " + NOSPOIL),
        *report("Supporting characters", "character", "Character Researcher", "Supporting characters", about="The story and sub characters around the leads and what each is for. " + NOSPOIL),
        *report("Character graph", "graph", "Character Researcher", "Character graph", about="Use the three character reports. " + NOSPOIL),
        *report("Emotional graph", "emotion", "Character Researcher", "Emotional graph", about="Use the character graph and the genre guide. " + NOSPOIL),
        *report("Action, tone and endings", "craft", "Audience Research Analyst", "Action, tone and endings", about=NOSPOIL),
        *report("Looks, period and setting", "setting", "Audience Research Analyst", "Looks and setting", about="Describe traits; never name a real person, actor or brand."),
        *report("Target audience", "target", "Audience Research Analyst", "Target audience", about="Keep audiences apart and give the geolocation of each."),
        ("Direction Product Owner", "Approval", "Approve the plot choices research", "A person reads the reports and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("R3", "Direction", "audit", "Creative and market alignment", "The plot choices research (R2), the genre research (R1) and the locked creative direction of the genre and its products, as given in the project input.", [
        *report("Alignment comparison", "compare", "Creative Strategist", "Alignment", stage="Direction", about="Put each locked creative choice (crime, protagonists, villain, ending, period, scale, medium craft) next to what the research says. Do not change the direction. The creative strategist adds comments. " + NOSPOIL),
        *report("Conflicts and decisions", "decide", "Creative Strategist", "Alignment", stage="Direction", about="Recommend one option per conflict; the owner decides. " + NOSPOIL),
        *report("Market decision for the plot", "market", "Creative Strategist", "Alignment", stage="Direction", about="The marketing decision the plot and every product built on it follow, tied to the evidence or marked a hypothesis. " + NOSPOIL),
        ("Direction Product Owner", "Approval", "Approve the alignment", "A person reads the reports and the QA verdict, takes the decisions on the conflicts and accepts the alignment or sends it back.", "Approved or reasons.", H)]),
    ("W2", "Publishing", "audit", "Channel rules review", "The channels to review.", [
        ("Channel Rules Researcher", "Channels", "Collect each channel's formats and limits", "For each channel give the accepted file formats, size and length limits, caption and title limits and aspect ratios, each with the official page and the date read. Never answer from memory; say unverified.", "One entry per channel: formats and limits.", "Formats and limits"),
        ("Channel Rules Researcher", "Channels", "Collect each channel's money model and exclusivity", "For each channel give how the work earns (sales, ad share, subscriptions, tips), the fee, the payout rule and route to India, and any exclusivity that blocks other channels, each with source and date.", "One entry per channel: money and exclusivity.", "Money and exclusivity"),
        ("Channel Rules Researcher", "Channels", "Collect each channel's AI and content rules", "For each channel give the rule on AI-generated text, art, voice, music and video (declare, ban, label), the rating and content rules, and what happens on breach, each from the official page with the date read.", "One entry per channel: AI and content rules.", "Rules"),
        ("Channel Rules Researcher", "Channels", "Check each channel's API and analytics", "For each channel say whether an app may draft, publish, schedule and read analytics, the access approval needed, quota and cost, or that it is manual or CSV only. " + SRC, "One entry per channel: API and analytics.", "API and analytics"),
        ("Rules Verifier", "Channels", "Verify each channel rule at its source", "Open the official page for every rule. For each say supported, partly supported, not supported or unreachable, and quote the deciding line. Mark what you cannot confirm unverified; never repair an entry.", "Entries with a verdict per rule.", "Verification"),
        ("Rights and Policy Checker", "Channels", "Mark rule changes and the releases at risk", "Compare the entries with the previous ones and list every change that affects a planned release: what changed, which release, what must be redone.", "Changes and affected releases.", "Rights and policy"),
        ("Release Critic", "Channels", "Challenge the channel entries", "Name the rules that rest on one source or on memory, those that may have changed, and which planned release each puts at risk. Say what would change the recommendation.", "Weak entries and the releases they put at risk.", "Challenge"),
        ("Publishing Product Owner", "Approval", "Approve the channel entries", "A person checks the sources and the QA verdict and accepts the entries or sends them back.", "Approved or reasons.", H)]),
    ("W12", "Publishing", "generate", "Platform reach and support research", "The genre, the approved audience profile (A1) and channel rules (W2). Researches, for each product of the genre, which platforms publish it, which give it reach and which let the audience support it, and how big and how fit each is.", [
        (lambda c: (c[0], "Channels") + c[2:])(CHECKING_STEP("Channel Rules Researcher", "platform reach and support")),
        *report("Publishing platforms", "pubplatform", "Channel Rules Researcher", "Publishing platforms", stage="Channels", about="One report for the genre, with a section per product (novel, comics, film, game, audio, audiobook). Use the approved channel rules; do not repeat them."),
        *report("Reach platforms", "reachplatform", "Channel Rules Researcher", "Reach platforms", stage="Channels", about="Social and discovery platforms. Use the audience profile's segments, age, place and habits as the measure of fit."),
        *report("Support platforms", "supportplatform", "Channel Rules Researcher", "Support platforms", stage="Channels", about="Where the audience can pay the studio directly. Never suggest rewards for ratings."),
        ("Release Critic", "Channels", "Challenge the platform reports", "Name the platforms recommended on one source or on memory, those whose reach figures are old, and the ones the audience profile does not support. Say what would change the order.", "Weak entries and what would change the recommendation.", "Challenge"),
        ("Publishing Product Owner", "Approval", "Approve the platform reach and support", "A person reads the reports and the QA verdicts, takes the recommendation to the CEO in the Publishing chat, and records the CEO's answer here: approved, or the reasons it goes back.", "Approved with the CEO's answer, or reasons.", H)]),
    ("D2", "Audience", "generate", "Promotion and marketing research", "The product and genre (a division) and the approved direction.", [
        ("Campaign Planner", "Campaign", "Find which promotion formats work for this product", "List the promotion formats used for this product and genre (trailer, cover reveal, excerpt, panel reveal, devlog, behind the scenes) with what each costs to make and what happened for comparable works. " + SRC, "Formats with cost, results, sources and dates.", "Promotion formats"),
        ("Campaign Planner", "Campaign", "Find when and how often to post", "From comparable campaigns and each channel's guidance, say the launch phases, posting rhythm and best windows for this audience. Mark what is evidence and what is hypothesis.", "Phases and rhythm with evidence labels.", "Promotion formats"),
        ("Campaign Planner", "Campaign", "Find what the audience responds to", "List the hooks, themes and calls to action that comparable posts got a response to, and the ones that failed. " + SRC, "Responses with sources.", "Audience response"),
        ("Community and Support Lead", "Support", "Research community and support options", "Compare tips, membership, crowdfunding and direct sale for this product: fees, payout to India, what the studio can deliver each month, and what comparable creators offer. " + SRC, "Options with fees, payout and what is deliverable.", "Support options"),
        ("Community and Support Lead", "Support", "Research how comparable creators build a community", "Describe how comparable creators run community spaces and what they ask of fans, and which of it the studio could really keep up. Never suggest rewards for ratings.", "Community practices with sources.", "Support options"),
        ("Insights Analyst", "Insights", "Find what results promotion has had", "From published campaign results and platform guidance say what promotion can realistically deliver (views, followers, wishlists, sales) for work like this. Give low, middle and high with the assumption behind each.", "Realistic ranges with assumptions.", "Expected results"),
        ("Audience Product Owner", "Approval", "Approve the promotion research", "A person reads the findings and the QA verdict and accepts them or sends them back.", "Approved or reasons.", H)]),
    ("D3", "Audience", "generate", "Analysis research", "The channels in the approved channel entries and the product.", [
        ("Insights Analyst", "Insights", "List the metrics each channel gives", "For every channel in use list the metrics and exports it gives (views, watch time, retention, reach, interactions, followers, sales), how long they are kept and how to get them (API, CSV, manual). " + SRC, "Metrics per channel with source and date.", "Metrics"),
        ("Insights Analyst", "Insights", "Choose the comparisons that are fair", "Say which comparisons are fair: equal ages (24 hours, 7 days, 30 days), same channel, same format. Say which comparisons mislead and why.", "Fair and unfair comparisons.", "Metrics"),
        ("Insights Analyst", "Insights", "Define success and the leading numbers", "For each product say which numbers show the release is working, a realistic range, and which numbers are vanity. Keep observation, hypothesis and recommendation apart.", "Success measures with ranges.", "Success"),
        ("Insights Lead", "Insights", "Write the analysis plan", "Write the plan every release follows: what to collect and when, who enters manual numbers, how a missing value is shown (unavailable, never zero), how lessons become knowledge notes, and who accepts them.", "Analysis plan.", "Success"),
        ("Insights Lead", "Insights", "Write the manual fallback", "For channels without an API write how a person gets and enters the numbers (export, CSV, copy), how each row is marked manual with its date, and how freshness is shown.", "Manual fallback steps.", "Manual fallback"),
        ("Audience Product Owner", "Approval", "Approve the analysis plan", "A person reads the plan and the QA verdict and accepts it or sends it back.", "Approved or reasons.", H)]),
    # ---------------------------------------------------------------- level B: inside a project
    ("W3", "Publishing", "import", "Work intake", "The finished work: title, product type, length for a film, language, source project, files, and for audio the film or game it comes from.", [
        ("Rights and Policy Checker", "Intake", "Record the maturity rating", "State the maturity rating the work deserves with the reason, and which channels that rating rules out. Unknown stays unknown.", "Rating and affected channels.", "Rights record"),
        ("Rights and Policy Checker", "Intake", "Record who owns each part", "State who owns text, art, music, voice, likeness and source material and the licence of each. List every part with no proof of ownership.", "Ownership table with gaps.", "Rights record"),
        ("Rights and Policy Checker", "Intake", "Record what was AI-generated", "State what was AI-generated or AI-assisted (text, images, voice, music, video, translation) and with which tool, because channels ask for this declaration.", "AI-use record.", "Rights record"),
        ("Channel Planner", "Intake", "List the missing files and facts", "Say what is needed before the work can be planned: master files, cover, subtitles, music cue sheet, synopsis, tags, credits. Name who supplies each.", "Missing list with owners.", "Completeness"),
        ("Channel Planner", "Intake", "Check the work against the division plan", "Compare the work with the approved division direction and plan and say where it differs and what that means for the release.", "Differences and effect.", "Completeness"),
        ("Publishing Product Owner", "Approval", "Confirm the catalogue record", "A person confirms rights, rating and AI use or sends the record back.", "Confirmed or reasons.", H)]),
    ("W4", "Publishing", "generate", "Release plan", "The catalogue record, the approved direction and division plan and the owner's limits (budget, dates, exclusivity).", [
        ("Channel Planner", "Release plan", "Recommend channels for this work", "From the division plan and the catalogue record rank primary, reach and support channels with format, audience and reason; list the rejected ones and why.", "Ranked channels.", "Channel choice"),
        ("Channel Planner", "Release plan", "Order the windows", "Order the releases so an early one does not close a later one. State what each window needs and what happens if a window slips.", "Window order.", "Windows"),
        ("Channel Planner", "Release plan", "Set price, exclusivity and dates", "Give price, discount, exclusivity choices and dates, each with a reason, and the calendar with lead times for assets and approvals. Check them against the owner's limits.", "Price, exclusivity and calendar.", "Windows"),
        ("Channel Planner", "Release plan", "Estimate what the studio must deliver", "List what the studio must make and do for the plan (assets, accounts, posts, support) and whether it can, in the time.", "Delivery load and capacity.", "Windows"),
        ("Release Critic", "Release plan", "Challenge the release plan", "Check the plan against the verified channel entries and the approved research: order, exclusivity, price, dates, capacity, and what happens if one window slips.", "Risks and the changes they need.", "Challenge"),
        ("Rights and Policy Checker", "Release plan", "Check the plan against rights and rules", "Name every destination that breaks a rights, rating, AI or exclusivity rule, or rests on an unverified rule.", "Pass or problem list.", "Rights and policy"),
        ("Publishing Product Owner", "Approval", "Approve the release plan", "A person approves destinations, price and dates.", "Approved or reasons.", H)]),
    ("W5", "Publishing", "generate", "Asset kit per channel", "The approved release plan.", [
        ("Asset Lead", "Assets", "List the assets each channel needs", "For each destination list the assets (cover, trailer, clips, captions, press kit, capsule art, stems) with format, size, length and aspect ratio, from the verified channel entries.", "Asset list per channel.", "Asset list"),
        ("Asset Lead", "Assets", "Say which assets can be reused and which are new", "Say which asset is made once and cut for several channels, which must be made for one, and what each costs to make.", "Reuse and new work.", "Asset list"),
        ("Copy and Asset Adapter", "Assets", "Draft title, description and tags per channel", "Write title, description and tags for each channel in its limits and tone. No spoilers; the hook leads; the call to action is one.", "One variant per channel.", "Copy"),
        ("Copy and Asset Adapter", "Assets", "Draft captions, warnings and AI disclosure per channel", "Write the caption, content warning and AI-use declaration each channel requires, in its own words and limits.", "Captions and declarations per channel.", "Copy"),
        ("Copy and Asset Adapter", "Assets", "Write the brief for each media asset", "For each image, clip or trailer write the brief: what it shows, length, format, text on screen, what it must not show. No material above the channel's rating.", "Asset briefs.", "Briefs"),
        ("Release Operator", "Assets", "Supply or approve the media", "A person makes or approves the media files.", "Files and their checksums or paths.", H),
        ("Rights and Policy Checker", "Assets", "Validate limits, spoilers and disclosures", "Check each variant and file against the channel's limits and rules, the spoiler limit and the AI declaration.", "Pass or problem list.", "Rights and policy")]),
    ("W6", "Publishing", "other", "Publish and verify", "The approved variants and destinations.", [
        ("Copy and Asset Adapter", "Publish", "Prepare the upload package per destination", "For each destination assemble what the person uploads: the final files, title, description, tags, caption, warnings, AI declaration, visibility and schedule, in the order the channel's form asks for them.", "Upload package per destination.", "Upload package"),
        ("Copy and Asset Adapter", "Publish", "Write the publishing checklist", "Write the step-by-step checklist the person follows for each destination, including what to screenshot and which address to record, and what to do if the channel rejects the upload.", "Checklist per destination.", "Upload package"),
        ("Rights and Policy Checker", "Publish", "Run the pre-publish check", "Check the approval still matches files, destinations, visibility and schedule, and that no rule changed since approval.", "Ready list and blockers.", "Rights and policy"),
        ("Release Operator", "Publish", "Publish and record the addresses", "A person publishes, then checks each destination is live. An unsure outcome is NEEDS_REVIEW, never a blind retry.", "Per destination: state, address, time.", H),
        ("Live Checker", "Publish", "Verify the live release", "Open every recorded address. Compare files, title, copy, price, visibility, rating and AI disclosure with what was approved. Say matches or differs, and what differs; a person fixes it.", "Per destination: matches or differs, and what.", "Live check")]),
    ("W7", "Audience", "generate", "Campaign", "The work, its release dates and the goal.", [
        ("Campaign Planner", "Campaign", "Set the goal and the audience", "State what the campaign must achieve as a number with a date and who it is for, from the approved direction and the analysis plan. Give a realistic range.", "Goal and audience.", "Campaign plan"),
        ("Campaign Planner", "Campaign", "Set the phases", "Plan announcement, teaser, launch and after, each with a measurable aim, the channels and one call to action.", "Phases with aims.", "Campaign plan"),
        ("Campaign Planner", "Campaign", "Write the content calendar", "List dated posts per channel with the asset each needs and who makes it. Respect spoiler limit, rating and each channel's rules.", "Calendar.", "Calendar"),
        ("Campaign Planner", "Campaign", "Plan the measurement", "Say which numbers each phase is judged by, when they are read and how a manual number is entered, following the analysis plan.", "Measurement plan.", "Calendar"),
        ("Community and Support Lead", "Campaign", "Plan the community activity", "Say what is asked of the community and what it gets, who answers and how fast. No rewards for ratings; nothing the studio cannot keep up.", "Community plan.", "Community"),
        ("Community and Support Lead", "Campaign", "Plan how to handle criticism and mistakes", "Say how criticism, spoilers by others and errors in the studio's own posts are handled, who decides and what is never said.", "Response rules.", "Community"),
        ("Audience Product Owner", "Approval", "Approve the campaign", "A person approves the calendar.", "Approved or reasons.", H)]),
    ("W8", "Audience", "generate", "Support setup", "The studio or IP and what it can deliver each month.", [
        ("Community and Support Lead", "Support", "Choose the support services", "Compare tips, membership, crowdfunding and direct sale; fees and India payouts with source and date.", "Recommendation with sources.", "Support services"),
        ("Community and Support Lead", "Support", "Design the tiers and perks", "Design tiers and perks the studio can really deliver each month, with cost to the studio and what is promised in writing.", "Tiers and perks.", "Support services"),
        ("Community and Support Lead", "Support", "Write the page copy", "Write the support page: who it is for, what supporters get, what is never promised. No invented numbers.", "Page copy.", "Page"),
        ("Community and Support Lead", "Support", "Write the supporter care plan", "Say how supporters are thanked, how changes and delays are told and how a refund or complaint is handled.", "Care plan.", "Page"),
        ("Audience Product Owner", "Approval", "Create the accounts", "A person creates accounts and accepts terms.", "Account list or reasons.", H)]),
    ("W9", "Audience", "feedback", "Release retrospective", "The published posts with their exported metrics and the campaign goal.", [
        ("Insights Analyst", "Insights", "Collect the metrics", "Gather the metrics by channel and period as given. A missing value is unavailable, not zero; a manual value is marked manual with its date.", "Metrics by channel and period.", "Results"),
        ("Insights Analyst", "Insights", "Compare results with the goal", "Compare the numbers with the goal and ranges at equal ages (24 hours, 7 days, 30 days). Keep platforms apart. State what you cannot compare.", "Results against goal.", "Results"),
        ("Insights Analyst", "Insights", "Compare variants, formats and posting times", "Say which hook, format, length and posting time did better, how sure that is given the numbers, and what the numbers cannot tell.", "Variant comparison with confidence.", "Results"),
        ("Insights Analyst", "Insights", "State lessons as hypotheses", "Say what to repeat, stop and test, each tied to a number. Mark each as observation, hypothesis or recommendation.", "Lessons.", "Lessons"),
        ("Insights Lead", "Insights", "Propose knowledge notes", "Turn supported lessons into notes for the direction and story teams. Never change story canon; a note says what it came from.", "Proposed notes.", "Lessons"),
        ("Audience Product Owner", "Approval", "Activate the notes", "A person accepts the notes.", "Accepted notes.", H)]),
    ("W10", "Audience", "generate", "Promotion without paid ads", "The work, its release dates, the approved release plan and the studio's weekly time for promotion. No money is spent on advertising here.", [
        ("Campaign Planner", "Campaign", "Choose the free channels and accounts to use", "From the verified channel entries and the promotion research choose the free channels that fit this audience (social media such as Instagram, YouTube, Reddit, Threads, Bluesky, X, Pinterest, TikTok; Discord; a newsletter; the work's own pages on Goodreads, Letterboxd, itch.io or Steam). Say what each needs per week in hours and why it is worth it. Drop channels the studio cannot keep up.", "Chosen channels with weekly effort and reason.", "Free channels"),
        ("Campaign Planner", "Campaign", "Plan the content that costs only time", "Plan the content pillars and formats that need no budget: excerpts, behind the scenes, process, cover reveal, character posts, Shorts and Reels cut from the trailer. For each say the channel, the asset it reuses, the hook and the one call to action. Respect the spoiler limit and each channel's rating and AI rules.", "Content pillars and formats per channel.", "Free channels"),
        ("Campaign Planner", "Campaign", "Write the posting calendar", "Write a calendar of dated posts for launch week and the weeks around it, within the weekly time. Show what is made once and reused, and what a missed week does to the plan.", "Calendar with reuse and weekly hours.", "Free channels"),
        ("Community and Support Lead", "Campaign", "Plan taking part in communities", "List communities (subreddits, Discord servers, forums, reader and viewer groups) where the audience already is. For each give the self-promotion rule from its own page, how to take part before posting about the work, and what never to do. No spam, no hidden promotion.", "Communities with rules and how to take part.", "Communities"),
        ("Community and Support Lead", "Campaign", "Plan collaborations and cross-promotion", "Find creators, reviewers, newsletters, podcasts and festivals of the same audience that may feature the work for free: what to offer (review copy, interview, guest post), what to ask, how to approach honestly. Never pay for reviews or reward ratings.", "Outreach list with the offer and the approach.", "Outreach"),
        ("Community and Support Lead", "Campaign", "Plan press and listings", "List free listings and press that fit: indie game and book sites, festival and store submissions, directories, award entries without fees. Say what each needs and when.", "Listings and press with needs and dates.", "Outreach"),
        ("Campaign Planner", "Campaign", "Plan search and store-page work", "Plan the free work that makes the work found: title, description, tags and thumbnail for each channel, store-page text and images, links between the studio's pages. Check each against the channel's rules.", "Discovery checklist per channel.", "Discovery"),
        ("Insights Analyst", "Insights", "Plan free measurement", "Say which free analytics each channel gives, which numbers show the promotion works and a realistic range, how a manual number is entered and when numbers are read, following the analysis plan.", "Measurement plan with ranges.", "Free measurement"),
        ("Insights Analyst", "Insights", "Say what to stop and what to try next", "Say after how many weeks and which numbers a channel or format is dropped, kept or tested again, so effort is not spent on what does not work.", "Stop and try rules.", "Free measurement"),
        ("Audience Product Owner", "Approval", "Approve the promotion plan", "A person approves the channels, the calendar and the weekly time.", "Approved or reasons.", H)]),
    ("W11", "Audience", "generate", "Paid advertising (only when a budget exists)", "The work, a written budget and the date spending may start. Switched off until the owner confirms there is money for advertising.", [
        ("Audience Product Owner", "Campaign", "Confirm the budget and its limit", "A person confirms in writing that money for advertising exists, the total, the monthly limit and the date spending may start. Without it nothing in this workflow runs.", "Budget, limit and start date.", H),
        ("Insights Analyst", "Campaign", "Estimate what ads could return at this budget", "From published figures for comparable work and the platform's own guidance give low, middle and high results for the budget (reach, clicks, wishlists, sales) with the assumption behind each. Say plainly when the budget is too small to learn anything.", "Return range with assumptions.", "Ad estimate"),
        ("Campaign Planner", "Campaign", "Choose the ad platform and the first small test", "Choose the one platform that fits the audience and the product and design a small test: audience, formats, the creative variants to compare, the length and the spend. Say what a result must show before more money is spent.", "Test design.", "Ad test"),
        ("Campaign Planner", "Campaign", "Check the ad platform's rules for this work", "From the platform's own pages give its ad rules for this work: rating, AI-generated media, music rights, claims and targeting limits. Name any part of the work or the copy that breaks one. " + SRC, "Rules and breaches.", "Ad test"),
        ("Campaign Planner", "Campaign", "Set the spend limits and the stop rules", "Set daily and total limits, the result below which an ad is stopped, and who may change a limit. Nothing runs without a limit.", "Limits and stop rules.", "Ad test"),
        ("Audience Product Owner", "Approval", "Approve the spend", "A person approves the platform, the test and the limits, and places the ads and records what is spent.", "Approved spend or reasons.", H)]),
]
