#!/usr/bin/env python3
"""Jira issue manager via the REST API.

Subcommands:
  get         - Fetch an issue
  create      - Create a new issue
  update      - Update issue fields
  search      - JQL search
  comment     - Add a comment
  comment-list   - List comments on an issue (find comment IDs)
  comment-edit   - Edit an existing comment
  comment-delete - Delete a comment
  assign      - Assign an issue
  transition  - Move issue through workflow
  sprint      - Sprint operations (list, add)
  link        - Link two issues
  bulk-create - Create issues from a JSON file
  field-meta  - Discover field metadata for an issue

Configuration (environment):
  JIRA_BASE_URL                 https://your-site.atlassian.net, or the Server/DC root
  JIRA_EMAIL + JIRA_API_TOKEN   Cloud basic auth
  JIRA_PAT                      Server/Data Center personal access token (bearer)
  JIRA_DEPLOYMENT               cloud | server, overrides auto-detection

Custom field IDs differ per Jira instance. Set these only if you use the
feature; find the IDs with `field-meta`:
  JIRA_STORY_POINTS_FIELD   e.g. customfield_10016   (--points, story_points)
  JIRA_EPIC_LINK_FIELD      e.g. customfield_10014   (--epic; unset = use parent)
  JIRA_EPIC_NAME_FIELD      e.g. customfield_10011   (--epic-name on Epic create)
  JIRA_SPRINT_FIELD         e.g. customfield_10020   (sprint in `get` output)
"""

import argparse
import base64
import json
import os
import sys
import urllib.request
import urllib.error
import urllib.parse

import markdown_to_jira


def render_body(text, raw):
    """Convert Markdown to Jira wiki markup unless --raw was passed."""
    if raw or not text:
        return text
    return markdown_to_jira.convert(text)


def base_url():
    """Jira site root from JIRA_BASE_URL."""
    url = os.environ.get("JIRA_BASE_URL")
    if not url:
        print("Error: Set JIRA_BASE_URL (e.g. https://your-site.atlassian.net)", file=sys.stderr)
        sys.exit(1)
    return url.rstrip("/")


def is_cloud():
    """Decide Cloud vs Server/DC.

    JIRA_DEPLOYMENT=cloud|server wins; otherwise an *.atlassian.net host means
    Cloud; otherwise email + API token auth means Cloud and a PAT means Server/DC.
    """
    deployment = os.environ.get("JIRA_DEPLOYMENT", "").lower()
    if deployment in ("cloud", "server"):
        return deployment == "cloud"
    host = urllib.parse.urlparse(os.environ.get("JIRA_BASE_URL", "")).hostname or ""
    if host.endswith(".atlassian.net"):
        return True
    return bool(os.environ.get("JIRA_EMAIL") and os.environ.get("JIRA_API_TOKEN"))


def get_auth_header():
    """Build the Authorization header from environment variables."""
    email = os.environ.get("JIRA_EMAIL")
    api_token = os.environ.get("JIRA_API_TOKEN")
    if email and api_token:
        encoded = base64.b64encode(f"{email}:{api_token}".encode()).decode()
        return f"Basic {encoded}"

    pat = os.environ.get("JIRA_PAT")
    if pat:
        return f"Bearer {pat}"

    print("Error: Set JIRA_EMAIL + JIRA_API_TOKEN (Cloud) or JIRA_PAT (Server/Data Center)",
          file=sys.stderr)
    sys.exit(1)


def api_request(method, path, auth, data=None, params=None):
    """Make an authenticated request to the Jira REST API."""
    url = f"{base_url()}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", auth)
    req.add_header("Accept", "application/json")
    req.add_header("Content-Type", "application/json")
    if data is not None:
        req.data = json.dumps(data).encode("utf-8")
    try:
        with urllib.request.urlopen(req) as resp:
            body = resp.read()
            if body:
                return json.loads(body)
            return {"status": "ok"}
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        print(f"HTTP {e.code}: {e.reason}", file=sys.stderr)
        try:
            err = json.loads(body)
            print(json.dumps(err, indent=2), file=sys.stderr)
        except json.JSONDecodeError:
            print(body[:500], file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"Error: Could not reach Jira: {e.reason}", file=sys.stderr)
        sys.exit(1)


def custom_field(name):
    """Instance-specific custom field ID from JIRA_<NAME>_FIELD, or None."""
    return os.environ.get(f"JIRA_{name}_FIELD") or None


def require_custom_field(name, flag):
    field_id = custom_field(name)
    if not field_id:
        print(f"Error: {flag} needs JIRA_{name}_FIELD set to your instance's custom field ID. "
              f"Find it with `field-meta <ISSUE>`.", file=sys.stderr)
        sys.exit(1)
    return field_id


def parse_custom_fields(raw_list):
    """Parse typed custom field key=value pairs into a Jira API fields dict.

    Supported formats:
      field_id=value                  -> plain string
      field_id:select=value           -> {"value": "..."}
      field_id:select-id=id           -> {"id": "..."}
      field_id:json=<json_string>     -> parsed JSON
    """
    if not raw_list:
        return {}
    result = {}
    for entry in raw_list:
        eq_pos = entry.find("=")
        if eq_pos == -1:
            print(f"Error: Custom field must be KEY=VALUE, got: {entry}", file=sys.stderr)
            sys.exit(1)
        left = entry[:eq_pos]
        value = entry[eq_pos + 1:]

        if ":" in left:
            field_id, type_hint = left.split(":", 1)
        else:
            field_id = left
            type_hint = None

        if type_hint == "select":
            result[field_id] = {"value": value}
        elif type_hint == "select-id":
            result[field_id] = {"id": value}
        elif type_hint == "json":
            result[field_id] = json.loads(value)
        elif type_hint is None:
            result[field_id] = value
        else:
            print(f"Error: Unknown type hint ':{type_hint}'. "
                  f"Use :select, :select-id, or :json", file=sys.stderr)
            sys.exit(1)
    return result


def issue_url(key):
    return f"{base_url()}/browse/{key}"


def extract_issue_key(ref):
    """Extract issue key from URL or raw key."""
    if "/browse/" in ref:
        return ref.split("/browse/")[-1].split("?")[0]
    return ref.strip()


def _person(field):
    """Person display name (Cloud has no `name`, only displayName/emailAddress)."""
    if not field:
        return None
    return (field.get("name") or field.get("displayName")
            or field.get("emailAddress"))


def resolve_account_id(user, auth):
    """Map an email or display name to a Cloud accountId."""
    users = api_request("GET", "/rest/api/2/user/search", auth, params={"query": user})
    if not users:
        print(f"Error: accountId not found for {user!r}", file=sys.stderr)
        sys.exit(1)
    return users[0]["accountId"]


def user_field(user, auth):
    """Assignee value: Cloud assigns by accountId, Server/DC by username."""
    if is_cloud():
        return {"accountId": resolve_account_id(user, auth)}
    return {"name": user}


def set_epic(fields, epic_ref):
    """Link to an epic via JIRA_EPIC_LINK_FIELD, or `parent` when it is unset."""
    epic_key = extract_issue_key(epic_ref)
    link_field = custom_field("EPIC_LINK")
    if link_field:
        fields[link_field] = epic_key
    else:
        fields["parent"] = {"key": epic_key}


def format_issue(issue, verbose=False):
    """Format issue for display."""
    fields = issue.get("fields", {})
    points_field = custom_field("STORY_POINTS")
    out = {
        "key": issue["key"],
        "url": issue_url(issue["key"]),
        "summary": fields.get("summary"),
        "status": fields.get("status", {}).get("name"),
        "type": fields.get("issuetype", {}).get("name"),
        "assignee": _person(fields.get("assignee")),
        "priority": fields.get("priority", {}).get("name") if fields.get("priority") else None,
        "story_points": fields.get(points_field) if points_field else None,
    }
    if verbose:
        out["description"] = fields.get("description")
        out["labels"] = fields.get("labels", [])
        out["components"] = [c["name"] for c in fields.get("components", [])]
        out["created"] = fields.get("created")
        out["updated"] = fields.get("updated")
        out["reporter"] = _person(fields.get("reporter"))
        parent = fields.get("parent")
        if parent:
            out["parent"] = parent.get("key")
        sprint_field = custom_field("SPRINT")
        if sprint_field and fields.get(sprint_field):
            # Sprint field is often a string or list; pass it through as-is
            out["sprint"] = fields[sprint_field]
    return out


# --- Commands ---

def cmd_get(args):
    """Fetch an issue."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    issue = api_request("GET", f"/rest/api/2/issue/{key}", auth)
    print(json.dumps(format_issue(issue, verbose=True), indent=2))


def cmd_create(args):
    """Create a new issue."""
    auth = get_auth_header()

    fields = {
        "project": {"key": args.project},
        "summary": args.summary,
        "issuetype": {"name": args.type or "Task"},
    }

    if args.description:
        fields["description"] = render_body(args.description, args.raw)
    if args.points is not None:
        fields[require_custom_field("STORY_POINTS", "--points")] = args.points
    if args.assignee:
        fields["assignee"] = user_field(args.assignee, auth)
    if args.labels:
        fields["labels"] = args.labels
    if args.parent:
        fields["parent"] = {"key": extract_issue_key(args.parent)}
    if args.priority:
        fields["priority"] = {"name": args.priority}
    if args.components:
        fields["components"] = [{"name": c} for c in args.components]

    # Epic-specific fields
    issue_type = (args.type or "Task").lower()
    epic_name_field = custom_field("EPIC_NAME")
    if issue_type == "epic" and epic_name_field:
        # Older Jira requires Epic Name on Epic creation; Cloud does not
        fields[epic_name_field] = args.epic_name or args.summary
    if args.epic and issue_type != "epic":
        set_epic(fields, args.epic)

    custom = parse_custom_fields(getattr(args, "custom_field", None))
    fields.update(custom)

    key = api_request("POST", "/rest/api/2/issue", auth, {"fields": fields})["key"]
    print(json.dumps({
        "status": "created",
        "key": key,
        "url": issue_url(key),
    }, indent=2))


def cmd_update(args):
    """Update issue fields."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)

    fields = {}
    if args.summary:
        fields["summary"] = args.summary
    if args.description:
        fields["description"] = render_body(args.description, args.raw)
    if args.points is not None:
        fields[require_custom_field("STORY_POINTS", "--points")] = args.points
    if args.assignee:
        fields["assignee"] = user_field(args.assignee, auth)
    if args.labels:
        fields["labels"] = args.labels
    if args.priority:
        fields["priority"] = {"name": args.priority}
    if args.components:
        fields["components"] = [{"name": c} for c in args.components]

    custom = parse_custom_fields(getattr(args, "custom_field", None))
    fields.update(custom)

    if not fields:
        print("Error: No fields to update. Use --summary, --description, --points, etc.", file=sys.stderr)
        sys.exit(1)

    api_request("PUT", f"/rest/api/2/issue/{key}", auth, {"fields": fields})
    print(json.dumps({
        "status": "updated",
        "key": key,
        "url": issue_url(key),
    }, indent=2))


def cmd_search(args):
    """Search issues via JQL."""
    auth = get_auth_header()
    field_list = ["summary", "status", "issuetype", "assignee", "priority"]
    if custom_field("STORY_POINTS"):
        field_list.append(custom_field("STORY_POINTS"))
    params = {
        "jql": args.jql,
        "maxResults": args.max_results,
        "fields": ",".join(field_list),
    }
    # Cloud retired /search in favor of /search/jql; Server/DC still uses /search.
    path = "/rest/api/2/search/jql" if is_cloud() else "/rest/api/2/search"
    result = api_request("GET", path, auth, params=params)
    issues = [format_issue(i) for i in result.get("issues", [])]
    print(json.dumps({
        # Cloud's paginated search omits `total`; fall back to the page size.
        "total": result.get("total") if result.get("total") is not None else len(issues),
        "showing": len(issues),
        "issues": issues
    }, indent=2))


def cmd_comment(args):
    """Add a comment to an issue."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    result = api_request("POST", f"/rest/api/2/issue/{key}/comment", auth,
                         {"body": render_body(args.body, args.raw)})
    print(json.dumps({
        "status": "commented",
        "key": key,
        "comment_id": result.get("id"),
        "url": issue_url(key)
    }, indent=2))


def format_comment(c):
    """Format a comment object for display."""
    return {
        "id": c.get("id"),
        "author": _person(c.get("author")),
        "created": c.get("created"),
        "updated": c.get("updated"),
        "body": c.get("body"),
    }


def cmd_comment_list(args):
    """List comments on an issue (to discover comment IDs)."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    result = api_request("GET", f"/rest/api/2/issue/{key}/comment", auth,
                         params={"maxResults": args.max_results})
    comments = [format_comment(c) for c in result.get("comments", [])]
    print(json.dumps({
        "key": key,
        "total": result.get("total", len(comments)),
        "showing": len(comments),
        "comments": comments,
        "url": issue_url(key)
    }, indent=2))


def cmd_comment_edit(args):
    """Edit (replace the body of) an existing comment."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    result = api_request("PUT", f"/rest/api/2/issue/{key}/comment/{args.comment_id}",
                         auth, {"body": render_body(args.body, args.raw)})
    print(json.dumps({
        "status": "comment_edited",
        "key": key,
        "comment_id": result.get("id", args.comment_id),
        "url": issue_url(key)
    }, indent=2))


def cmd_comment_delete(args):
    """Delete a comment from an issue."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    api_request("DELETE", f"/rest/api/2/issue/{key}/comment/{args.comment_id}", auth)
    print(json.dumps({
        "status": "comment_deleted",
        "key": key,
        "comment_id": args.comment_id,
        "url": issue_url(key)
    }, indent=2))


def cmd_assign(args):
    """Assign an issue to a user."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    api_request("PUT", f"/rest/api/2/issue/{key}", auth,
                {"fields": {"assignee": user_field(args.user, auth)}})
    print(json.dumps({
        "status": "assigned",
        "key": key,
        "assignee": args.user,
        "url": issue_url(key),
    }, indent=2))


def cmd_transition(args):
    """Transition an issue to a new status."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)

    # List available transitions
    transitions = api_request("GET", f"/rest/api/2/issue/{key}/transitions", auth)
    available = transitions.get("transitions", [])

    if args.list:
        print(json.dumps({
            "key": key,
            "transitions": [{"id": t["id"], "name": t["name"]} for t in available]
        }, indent=2))
        return

    if not args.to:
        print("Error: --to <status> required (or use --list to see options)", file=sys.stderr)
        sys.exit(1)

    # Find matching transition (case-insensitive)
    target = args.to.lower()
    match = None
    for t in available:
        if t["name"].lower() == target:
            match = t
            break
    if not match:
        # Try substring match
        for t in available:
            if target in t["name"].lower():
                match = t
                break

    if not match:
        names = [t["name"] for t in available]
        print(f"Error: No transition matching '{args.to}'. Available: {names}", file=sys.stderr)
        sys.exit(1)

    payload = {"transition": {"id": match["id"]}}

    # Add resolution if provided, or auto-set for Close/Done transitions
    resolution = args.resolution
    if not resolution and match["name"].lower() in ("close", "closed", "done", "resolved"):
        resolution = "Done"
    if resolution:
        payload["fields"] = {"resolution": {"name": resolution}}

    api_request("POST", f"/rest/api/2/issue/{key}/transitions", auth, payload)
    print(json.dumps({
        "status": "transitioned",
        "key": key,
        "to": match["name"],
        "url": issue_url(key),
    }, indent=2))


def resolve_board_id(auth, project):
    """Find the board ID for a project key via the agile API."""
    result = api_request("GET", "/rest/agile/1.0/board",
                         auth, params={"projectKeyOrId": project})
    boards = result.get("values", [])
    if not boards:
        print(f"Error: No board found for project '{project}'", file=sys.stderr)
        sys.exit(1)
    return str(boards[0]["id"])


def cmd_sprint(args):
    """Sprint operations."""
    auth = get_auth_header()

    if args.action == "list":
        if args.board_id:
            board_id = args.board_id
        elif args.project:
            board_id = resolve_board_id(auth, args.project)
        else:
            print("Error: --board-id or --project required", file=sys.stderr)
            sys.exit(1)
        result = api_request("GET", f"/rest/agile/1.0/board/{board_id}/sprint",
                             auth, params={"state": "active"})
        sprints = result.get("values", [])
        print(json.dumps({
            "board_id": board_id,
            "sprints": [{"id": s["id"], "name": s["name"], "state": s["state"]} for s in sprints]
        }, indent=2))

    elif args.action == "add":
        if not args.sprint_id or not args.issues:
            print("Error: --sprint-id and --issues required", file=sys.stderr)
            sys.exit(1)
        keys = [extract_issue_key(i) for i in args.issues]
        api_request("POST", f"/rest/agile/1.0/sprint/{args.sprint_id}/issue",
                    auth, {"issues": keys})
        print(json.dumps({
            "status": "added_to_sprint",
            "sprint_id": args.sprint_id,
            "issues": keys
        }, indent=2))


def cmd_link(args):
    """Link two issues."""
    auth = get_auth_header()
    api_request("POST", "/rest/api/2/issueLink", auth, {
        "type": {"name": args.link_type},
        "inwardIssue": {"key": extract_issue_key(args.inward)},
        "outwardIssue": {"key": extract_issue_key(args.outward)}
    })
    print(json.dumps({
        "status": "linked",
        "type": args.link_type,
        "inward": extract_issue_key(args.inward),
        "outward": extract_issue_key(args.outward)
    }, indent=2))


def cmd_field_meta(args):
    """Discover field metadata (names, types, allowed values) for an issue."""
    auth = get_auth_header()
    key = extract_issue_key(args.issue)
    result = api_request("GET", f"/rest/api/2/issue/{key}/editmeta", auth)
    fields_meta = result.get("fields", {})

    if args.field:
        f = fields_meta.get(args.field)
        if not f:
            print(f"Error: Field '{args.field}' not found in editmeta for {key}", file=sys.stderr)
            sys.exit(1)
        out = {
            "field_id": args.field,
            "name": f.get("name"),
            "required": f.get("required", False),
            "schema": f.get("schema"),
            "operations": f.get("operations", []),
        }
        vals = f.get("allowedValues", [])
        if vals:
            out["allowed_values"] = [
                {"id": v.get("id"), "value": v.get("value"), "disabled": v.get("disabled", False)}
                for v in vals
            ]
        print(json.dumps(out, indent=2))
        return

    required = []
    for fid, f in fields_meta.items():
        if not f.get("required"):
            continue
        entry = {
            "field_id": fid,
            "name": f.get("name"),
            "schema_type": f.get("schema", {}).get("type"),
            "schema_custom": f.get("schema", {}).get("custom", ""),
        }
        vals = f.get("allowedValues", [])
        if vals:
            active = [v for v in vals if not v.get("disabled")]
            entry["sample_values"] = [
                {"id": v.get("id"), "value": v.get("value")}
                for v in active[:5]
            ]
        required.append(entry)
    print(json.dumps({"issue": key, "required_fields": required}, indent=2))


def cmd_bulk_create(args):
    """Create multiple issues from a JSON file."""
    auth = get_auth_header()
    with open(args.file, "r") as f:
        issues_data = json.load(f)

    if not isinstance(issues_data, list):
        print("Error: JSON file must contain an array of issue objects", file=sys.stderr)
        sys.exit(1)

    results = []
    for item in issues_data:
        project = item.get("project") or args.project
        if not project:
            print(f"Error: No project for {item['summary']!r}. Pass --project or set "
                  f"\"project\" on the item.", file=sys.stderr)
            sys.exit(1)
        fields = {
            "project": {"key": project},
            "summary": item["summary"],
            "issuetype": {"name": item.get("type", "Task")},
        }
        if item.get("description"):
            fields["description"] = render_body(item["description"], args.raw)
        if item.get("points") is not None:
            fields[require_custom_field("STORY_POINTS", "\"points\"")] = item["points"]
        if item.get("assignee"):
            fields["assignee"] = user_field(item["assignee"], auth)
        if item.get("labels"):
            fields["labels"] = item["labels"]
        if item.get("priority"):
            fields["priority"] = {"name": item["priority"]}

        # Epic Name for Epic type
        item_type = item.get("type", "Task").lower()
        epic_name_field = custom_field("EPIC_NAME")
        if item_type == "epic" and epic_name_field:
            fields[epic_name_field] = item.get("epic_name", item["summary"])
        # Epic link: per-item override or global --epic flag (not valid for Epic type)
        epic_key = item.get("epic") or getattr(args, "epic", None)
        if epic_key and item_type != "epic":
            set_epic(fields, epic_key)

        new_key = api_request("POST", "/rest/api/2/issue", auth, {"fields": fields})["key"]
        entry = {"key": new_key, "summary": item["summary"],
                 "url": issue_url(new_key)}
        results.append(entry)
        print(f"  Created {new_key}: {item['summary']}", file=sys.stderr)

    print(json.dumps({"status": "bulk_created", "count": len(results), "issues": results}, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Jira issue manager")
    sub = parser.add_subparsers(dest="command", required=True)

    # get
    p_get = sub.add_parser("get", help="Fetch an issue")
    p_get.add_argument("issue", help="Issue key (PROJ-1234) or URL")

    # create
    p_create = sub.add_parser("create", help="Create a new issue")
    p_create.add_argument("--project", "-p", required=True, help="Project key (e.g., PROJ)")
    p_create.add_argument("--summary", "-s", required=True, help="Issue title")
    p_create.add_argument("--description", "-d", help="Issue description")
    p_create.add_argument("--type", "-t", default="Task", help="Issue type (default: Task)")
    p_create.add_argument("--points", type=float, help="Story points (needs JIRA_STORY_POINTS_FIELD)")
    p_create.add_argument("--assignee", help="Assignee (email or username)")
    p_create.add_argument("--labels", nargs="+", help="Labels")
    p_create.add_argument("--parent", help="Parent issue key (for sub-tasks)")
    p_create.add_argument("--priority", help="Priority (e.g., High, Medium, Low)")
    p_create.add_argument("--components", nargs="+", help="Components")
    p_create.add_argument("--epic", help="Epic key to link this issue to (e.g., PROJ-123)")
    p_create.add_argument("--epic-name", help="Epic Name, used when JIRA_EPIC_NAME_FIELD is set (defaults to summary)")
    p_create.add_argument("--raw", action="store_true", help="Treat description as raw Jira wiki markup; skip Markdown conversion")
    p_create.add_argument("--custom-field", action="append", help="Custom field as KEY=VALUE with optional type: KEY:select=V, KEY:select-id=V, KEY:json=V. Repeat the flag for multiple fields.")

    # update
    p_update = sub.add_parser("update", help="Update issue fields")
    p_update.add_argument("issue", help="Issue key or URL")
    p_update.add_argument("--summary", help="New summary")
    p_update.add_argument("--description", help="New description")
    p_update.add_argument("--points", type=float, help="Story points (needs JIRA_STORY_POINTS_FIELD)")
    p_update.add_argument("--assignee", help="Assignee")
    p_update.add_argument("--labels", nargs="+", help="Labels")
    p_update.add_argument("--priority", help="Priority")
    p_update.add_argument("--components", nargs="+", help="Components")
    p_update.add_argument("--raw", action="store_true", help="Treat description as raw Jira wiki markup; skip Markdown conversion")
    p_update.add_argument("--custom-field", action="append", help="Custom field as KEY=VALUE with optional type: KEY:select=V, KEY:select-id=V, KEY:json=V. Repeat the flag for multiple fields.")

    # search
    p_search = sub.add_parser("search", help="Search via JQL")
    p_search.add_argument("jql", help="JQL query string")
    p_search.add_argument("--max-results", type=int, default=20, help="Max results (default: 20)")

    # comment
    p_comment = sub.add_parser("comment", help="Add a comment")
    p_comment.add_argument("issue", help="Issue key or URL")
    p_comment.add_argument("body", help="Comment text")
    p_comment.add_argument("--raw", action="store_true", help="Treat body as raw Jira wiki markup; skip Markdown conversion")

    # comment-list
    p_clist = sub.add_parser("comment-list", help="List comments on an issue (to find comment IDs)")
    p_clist.add_argument("issue", help="Issue key or URL")
    p_clist.add_argument("--max-results", type=int, default=50, help="Max comments (default: 50)")

    # comment-edit
    p_cedit = sub.add_parser("comment-edit", help="Edit an existing comment")
    p_cedit.add_argument("issue", help="Issue key or URL")
    p_cedit.add_argument("comment_id", help="Comment ID (see comment-list)")
    p_cedit.add_argument("body", help="New comment text")
    p_cedit.add_argument("--raw", action="store_true", help="Treat body as raw Jira wiki markup; skip Markdown conversion")

    # comment-delete
    p_cdel = sub.add_parser("comment-delete", help="Delete a comment")
    p_cdel.add_argument("issue", help="Issue key or URL")
    p_cdel.add_argument("comment_id", help="Comment ID (see comment-list)")

    # assign
    p_assign = sub.add_parser("assign", help="Assign an issue")
    p_assign.add_argument("issue", help="Issue key or URL")
    p_assign.add_argument("user", help="Email or display name (Cloud), username (Server/DC)")

    # transition
    p_trans = sub.add_parser("transition", help="Transition issue status")
    p_trans.add_argument("issue", help="Issue key or URL")
    p_trans.add_argument("--to", help="Target status name")
    p_trans.add_argument("--resolution", help="Resolution name (auto-set to 'Done' for Close transitions)")
    p_trans.add_argument("--list", action="store_true", help="List available transitions")

    # sprint
    p_sprint = sub.add_parser("sprint", help="Sprint operations")
    p_sprint.add_argument("action", choices=["list", "add"], help="Action")
    p_sprint.add_argument("--board-id", help="Board ID")
    p_sprint.add_argument("--project", help="Project key to auto-discover board ID (e.g., PROJ)")
    p_sprint.add_argument("--sprint-id", help="Sprint ID (for 'add')")
    p_sprint.add_argument("--issues", nargs="+", help="Issue keys (for 'add')")

    # link
    p_link = sub.add_parser("link", help="Link two issues")
    p_link.add_argument("inward", help="Inward issue key")
    p_link.add_argument("outward", help="Outward issue key")
    p_link.add_argument("--link-type", default="Relates", help="Link type (default: Relates)")

    # bulk-create
    p_bulk = sub.add_parser("bulk-create", help="Create issues from JSON file")
    p_bulk.add_argument("file", help="JSON file with array of issue objects")
    p_bulk.add_argument("--project", "-p", help="Default project key (items may override)")
    p_bulk.add_argument("--epic", help="Epic key to link all created issues to")
    p_bulk.add_argument("--raw", action="store_true", help="Treat per-item description as raw Jira wiki markup; skip Markdown conversion")

    # field-meta
    p_fmeta = sub.add_parser("field-meta", help="Discover field metadata for an issue")
    p_fmeta.add_argument("issue", help="Issue key (used to discover project/type fields)")
    p_fmeta.add_argument("--field", help="Specific field ID to inspect (e.g., customfield_10016)")

    args = parser.parse_args()
    commands = {
        "get": cmd_get, "create": cmd_create, "update": cmd_update,
        "search": cmd_search, "comment": cmd_comment, "assign": cmd_assign,
        "comment-list": cmd_comment_list, "comment-edit": cmd_comment_edit,
        "comment-delete": cmd_comment_delete,
        "transition": cmd_transition, "sprint": cmd_sprint, "link": cmd_link,
        "bulk-create": cmd_bulk_create, "field-meta": cmd_field_meta,
    }
    commands[args.command](args)


if __name__ == "__main__":  # pragma: no cover
    main()
