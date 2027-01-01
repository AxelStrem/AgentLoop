"""Read and edit a project tracker the way AUTOTASK.md asks, without breaking the file.

    python tracker.py queue [--owner <name>] [--assigned-only] [--takers <json>]
                                               what is free to take, in order, and the signals
    python tracker.py next [--prefer <handle>] [--owner <name>] [--assigned-only] [--takers <json>]
                                               the first of those, or the signal, as JSON - or the
                                               item preferred, if it is free to take; with --owner,
                                               that user's items come before everything flagged first;
                                               an item for an account - its `for` column, else
                                               one it mentions (@<name>) in its title, or at the
                                               end of its last comment not by a loop - is only
                                               for the loops signed in as that account; with
                                               --assigned-only, only such items are offered, and
                                               one for no one is held; with --takers, the workers
                                               the loop may be on and the tags each must have and
                                               must not have, {"<worker>": {"require": [tags],
                                               "exclude": [tags], "levels": [complexities]}},
                                               only an item one of them may take, saying which
                                               in `takers`
    python tracker.py claim <handle> [--worker <name>] [--loop <name>] [--again] [--hold-only] [--assigned-only]
                                               mark an item as an agent loop's to work - refused
                                               if another loop has it, or it is for another
                                               account - as JSON, with the name of the agent at
                                               it for the page to show; an item for no one
                                               becomes the loop's account's. --hold-only marks
                                               it as being worked and nothing more, whoever it
                                               is for: what a loop transcribing it does.
                                               --assigned-only refuses an item for no one
    python tracker.py halt <handle> --loop <name>  its session ended unfinished; still that loop's
    python tracker.py release <handle>         let go of it again
    python tracker.py finish [<handle>]        finish an item at testing nobody is to check
                                               first - not flagged review, manual or asked - or
                                               every such item: the loop's, after its work record
    python tracker.py bench sit|leave --loop <machine>/<loop>
                                               take or give up an idle loop's seat on the
                                               tracker's bench, as the key's account
    python tracker.py show <handle> [--json]   one item in full, open or closed: its fields, the
                                               items around it - parent, after, what it holds up,
                                               parts, siblings - and its conversation; or a
                                               Discussion topic, or a feature, likewise
    python tracker.py about                    the project, as its tracker describes it
    python tracker.py tag [<tag>] [--json]     what the project says about a tag, or which say
                                               anything
    python tracker.py move <handle> <stage> [--complexity c] [--points n] [--note text]
                                               set an open item's stage, how hard it is, how
                                               much work it is, and what the move did
                           [--review]          ... and flag it review: a person checks it at
                                               testing before it closes; the note says what
    python tracker.py note <handle> <text>     add a comment to an open item's conversation,
                                               whatever its stage or flags - or to a Discussion
                                               topic's or a feature's
    python tracker.py ask <handle> <question>  add a question to it, move it to planning and flag
                                               it asked: it waits on a person
    python tracker.py ask-unpushed <handle> <question>
                                               the loop's: the same on an item whose commits could
                                               not be pushed, one at testing too
    python tracker.py answered [<handle> ...]  the loop's: take the asked flag off each item -
                                               of those named, or every one - whose question a
                                               person answered by clicking its controls, and say
                                               so in a comment; prints {"lifted": [handles]}
    python tracker.py after <handle> <h> ...   add items it waits on
    python tracker.py file <handle> <title> [--labels a,b] [--points N] [--parent h]
                                         [--after a,b] [--note text]   a new item, at filed
                           [--complexity c]    ... at ready, that hard to build, the note its
                                               plan: it is built with no triage before it
                           [--ask question]    ... at planning, flagged asked, the question asked
                           [--review]          ... flagged review, the note saying what a person
                                               is to check at testing
                           [--into project]    ... in another project's tracker, for work that is
                                               its
                           [--for username]    ... for that account, its `for` column (assignee)
                                               set: only when a person or the project says so
    python tracker.py topic <handle> <title> [--note text]
                                               a new topic on the Discussion tab, for something to
                                               talk over that is neither an item nor a feature; the
                                               note, if any, its first comment
    python tracker.py rule [<rule>]            the project's rules, a line each - or one in full,
                                               its conversation too
    python tracker.py require <rule> --note text
                                               mark a rule as needed, the note saying why: a loop
                                               files one item from it once no item is being worked
    python tracker.py work <handle> --kind k --model m [--moved 'a > b'] [--points n] [--cost $]
                         [--read k] [--written k] [--output k] [--turns n] [--minutes m] [--lines n]
                                               the loop's record of a session on an item
    python tracker.py check                    ask the server for its open list: does it parse
    python tracker.py attach <file>            keep a picture or a sound on the server, and print
                                               the path a comment shows or plays it by:
                                               ![what it is](path)
    python tracker.py fetch <path>             a plain file kept beside the tracker - a feedback
                                               report's state or log - saved in the scratch folder,
                                               a .gz one unpacked; prints where
    python tracker.py projects                 the other projects beside this one, a line each
    python tracker.py sounds [--fetch]         the sounds on open items marked for transcription,
                                               as JSON - with --fetch, each fetched into the
                                               scratch folder too
    python tracker.py heard <handle> <at> <path> <text>
                                               a transcript written under a sound marked for
                                               transcription in the comment dated <at>, the sound
                                               then marked transcribed
    python tracker.py append <list> <json>     a record appended to a list the project's own
                                               document declares - not one tracker.py governs -
                                               its address under the root, the record a JSON
                                               object or @<file>: fields typed by their JSON, a
                                               list of objects appended under it; prints the new
                                               entry's address
    python tracker.py people                   the people the server keeps an account for, as
                                               JSON: [{"username", "name"}]
    python tracker.py access                   for a loop: what the account the key acts as may do
                                               with the tracker, as JSON: {"account": its username,
                                               or null where the server refuses the key, "edit":
                                               may it write to it, "text": may it read its text}
    python tracker.py inbox [--fetch]          the quick-add requests waiting to be filed, as
                                               JSON - each with its sounds marked for
                                               transcription; with --fetch, fetched too
    python tracker.py inbox-heard <added> <path> <text>
                                               a transcript written under a sound in the request
                                               of <added>, as heard writes one in a comment
    python tracker.py take <added> <handle> <title> [--labels a,b] [--parent h] [--after a,b]
                         [--for username]
                                               the request of <added> filed as an item - the
                                               request's owner its owner, the request's text its
                                               first comment - and taken off the list; as JSON
    python tracker.py inbox-drop <added>       an empty request taken off the list
    python tracker.py inbox-claim <added>      the request of <added> marked as this loop's while
                                               it files it, as claim marks an item; as JSON
    python tracker.py inbox-release <added>    a request claimed let go of again
    python tracker.py spawn <rule>             a rule that is due or needed spawned into the open
                                               items, as JSON

A sound in a comment marked for transcription - ![transcribe](sounds/<doc>/<time>.webm), the
page's box ticked on its player, as it is on a recording made there - holds its item back until
it is transcribed: queue lists the item as unheard and next names it in `unheard`, whoever it is
for, since what was said is not known until it is heard - on an item at ready, planning or filed,
flagged manual or not, but not on one flagged asked, nor at testing, later or parts. A sound with
any other alt text - an audio file dropped in, ![](...) - is not an instruction and holds nothing.
A transcribed sound is ![transcribed](...), its transcript quoted on the lines under it; heard
writes both, and is the one command that changes a comment already made - only to add that, on an
item at any stage. A loop transcribing an item claims it with --hold-only first, and leaves alone
one claimed already.

An item's conversation is a list of comments, each dated and signed: AGENT_AUTHOR signs what this
adds - the loop sets it to the model and effort of the session - and 'agent' when nothing does.
A comment is markdown, and keeps its lines.

Any text - a comment, a question - can be given as @<path> instead, read from that file: text
written with an editor never passes through a shell, which would run what it quotes in backticks
or $( ).

The trackers in one folder of the server are open to each other. An item of another project is named
project:handle - engine:physics, the project being its tracker's file name - and can be read
(show), waited on (after, file --after), and filed into (file --into); nothing else in another
project's tracker is an agent's to change. An item filed --into begins with where it came from,
OVERSEER_ITEM, which the loop sets to the item its session works.

An item's owner is the person it belongs to. One filed - here or --into another project - is given
the owner of OVERSEER_ITEM, the item the session works, if it has one. An item an agent loop is
working on is marked working: the loop claims it once it has picked it, and releases it once its
work is upstream. queue and next leave a claimed item to the loop that holds it; the other commands do
not refuse one, as the session working it is the one that holds it. On a server, the claim is the
template's claim button pressed, which refuses an item already claimed: one write, so two loops
claiming at once cannot both have it. The press also records the account whose key pressed it in
`worker_by`, and the claim then writes the item's `worker` - --worker, else AGENT_AUTHOR. The row
draws that account's chip beside the model while the item is worked; release takes both out.
The claim's --loop names the loop on the item too. One whose session ended before its work was
committed stays claimed, and halt marks it so, until its loop goes on with it (item held-items).
An item for no one - its `for` column, `assignee`, empty - is then given that account, which
release leaves: the item stays that bot's, and only its loops take it again.

file --for <username> (and take --for) files an item for a named account, as the page's `for`
column does: refused unless the server keeps that account (people). Only the column counts - a
mention in --note does not, the note being a loop's comment. A session uses it only when told to,
by a person in the item it works or by the project's definition, never to route work by itself.

A quick-add request (item quick-add) is an entry of the template's Inbox list, keyed by its
`added`: an `owner` and a `text`, which may hold a recording as a comment does. A loop files each
as an item and takes it off the list (take); its sounds are transcribed into it first, so that a
filing that fails is not paid for twice. The first comment of an item so filed names the request,
and take refuses one already filed, so two loops cannot file it twice. One with `held` true is
still being written (item quick-add-hold): the page makes each new request so, and its writer
releases it with the button on its row. Until then next and inbox leave it out, and inbox-claim is
refused. A template from before the hold has no such field, and its requests are free at once.

A rule (item tracker-rules) is an entry of the template's Rules list: an item to be made again and
again. The template spawns it - copies it with its comments into Items, and leaves only its first
comment on it. One with `every` above 0 is due once its `next_at` has passed: next names those in
`rules`, and a loop spawns each with spawn, which presses the template's hidden button for it. That
button refuses a rule not due and sets the next time in the same write, so two loops pressing at
once spawn one item. A rule can also be needed (item flagged-workflow-rules): its `wanted`, which
require sets for an agent and a button on its row for a person, and which the template clears as it
spawns the rule. next names such a rule only while no item is worked by a running loop - a halted one
does not count - so that several who need the same run, a full test suite say, get one, made after
all their work. Each says why in a comment on the rule, which goes to the item. A rule is no item: no stage or flag of one is read, and nothing waits on it.
Its handle is from the same pool as the items' and topics', so none of those may be given it.

A comment names an item as <#handle>, which the page draws as the item's chip; show adds the
item's title after it - <#handle> (Its title) - so it reads without asking, and leaves code alone.
A topic of the project's Discussion tab is named <:handle>, and a feature of its Features tab
<$HANDLE>, and show titles each the same way. show and note take a topic's or a feature's handle as
they take an item's, to read it and comment on it; nothing else does, for neither is ever work - no
stage, flag or after is a topic's or a feature's, and the queue reads only the items.

A tracker either writes the whole project out, or inherits the project template - its root
`<projects/project_template.os/project> project (...) {` holding `- name`, `- description` and the
entries of `- Items {`, `- Labels {` and `- History {` - and leaves the stages and complexities to
the template. The server names the library templates a document inherits (`bases`) and hands
out their text as `library:<path>`, so the template read is the one the server runs with; its
`template_version` must be one this tracker.py knows (TEMPLATE_VERSIONS), or the command stops
saying which is newer.

A tracker is a document on an Overseer server, never a file here: --doc is its name there
(alice/projects/game.os), on the server OVERSEER_URL names, reached as the account whose key is
kept in the file OVERSEER_KEY_FILE names. It is read as written, and each edit is sent as it is
made - a field set, an entry appended - so nothing is committed afterwards and nothing needs a
lock. A comment there is by that account, with what AGENT_AUTHOR names - the model - as its
status; the pictures its comments show are fetched into AGENT_SCRATCH to be opened. With
OVERSEER_CACHE naming a folder, a copy of each tracker read is kept there with its tag, and the
server sends the text again only once it changed. History kept in part files, a week to each, is
read from them too, each part a copy of its own.

Every command takes --doc, the tracker; OVERSEER_TRACKER sets the default. Edits refuse what the
rules forbid an agent: touching an item waiting on
a person - at testing or later, or flagged manual or asked - or on its parts, at parts, beyond a
comment, which any open item takes; an after
that names an item's own part, which it waits on already, or its parent or one above; finishing
or cancelling one, moving one flagged discuss to ready, moving one to ready while its complexity is
still unassigned, changing a complexity already set, moving one to parts that has no open parts, and touching History. Of the flags, an agent sets only three, and only this way: asked, by ask or by
file --ask; auto, which file sets by itself when the agent loop runs it (AGENTIC_LOOP is set) -
an item filed because a person asked for it is not auto; and review, by move --review or file
--review, always with a note saying what a person is to check or decide (item agent-review) -
refused on a template from before review. None of them is ever taken off by an agent.

An item that reaches testing is finished by the loop with finish, after the session's work record
is written, so that the record goes to History with it - unless a person is to check it first: it is
flagged review, a person's flag (the project template from version 3), or manual or asked, which
are a person's already (item autoaccept). On a template from before review - its Flags without it -
only an item flagged trusted, the flag review replaced, is finished. finish is the loop's, like
claim, release and work: it refuses anything else, an item with open parts, or one a loop has
claimed - that loop lets go of it once its work is committed and pushed, and finishes it then
(item finish-after-push) - and move still refuses finished to everyone.
"""
import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT = os.environ.get('OVERSEER_TRACKER')
# The versions of the project template this tracker.py reads: its `template_version`, which
# Overseer raises whenever the stages, complexities, flags or an item's fields change.
TEMPLATE_VERSIONS = (1, 2, 3, 4)
# How the server names a document of its libraries (overseer:library-source).
LIBRARY_PREFIX = 'library:'

# The order a save writes an entry's fields in: the template's. After them come the item's lists,
# each in the div that folds it away: its conversation, then the agents' work on it.
ORDER = ['added', 'handle', 'owner', 'assignee', 'title', 'stage', 'parent', 'after', 'labels', 'flags', 'points', 'complexity',
         'pinned', 'working', 'touched_at']
# A feature's own fields, in the template's order, the texts its Detail fold holds, and what each
# of its relations - tags of other features' handles - is called on its card. Its canvas place, x and
# y, is hidden in the template and not shown here: features.py reads and writes it.
FEATURE_ORDER = ['added', 'handle', 'standing', 'title', 'requires', 'incompatible', 'synergies', 'touched_at']
FEATURE_DETAIL = ['description', 'pros', 'cons']
FEATURE_RELATIONS = {'requires': 'needs', 'incompatible': 'excludes', 'synergies': 'goes with'}
TALK = ('Talk', 'Comments', ['at', 'author', 'status', 'body'])
WORK = ('Agents', 'Work', ['at', 'kind', 'model', 'moved', 'points', 'cost', 'read', 'written', 'output',
                           'turns', 'minutes', 'lines'])
KINDS = [TALK, WORK]
# The stages a person moves an item out of.
OWNERS = {'testing', 'later'}
# The stage of an item with nothing left on it but its open parts: the template moves it to testing
# by itself once the last of them closes, so no agent touches it meanwhile.
PARTS = 'parts'
# The stages that close an item, moving it to History: the owner's to pick, never an agent's.
CLOSING = {'finished', 'cancelled'}
PRIORITY = ['ready', 'planning', 'filed']
# The flags that hold an item for a person: no agent takes it, or touches it, while it has one.
HELD = ['manual', 'asked']
# The flag of an item a person is to check at testing: the loop finishes every other item that
# reaches it (item autoaccept), but for those held for a person already (HELD).
REVIEW = 'review'
# What a template from before review had instead: the flag of the only items the loop finished
# (item trusted-item), still read from a tracker whose template has no review flag.
TRUSTED = 'trusted'
# The template's complexity: an item with no complexity line has not been judged yet.
UNASSIGNED = 'unassigned'
# What the template's claim button says when another loop has the item.
TAKEN = 'another agent is working on it'
# What its claim button on a quick-add request says while the writer holds the request for editing.
HELD_FOR_EDITING = 'held for editing'
EMPTY = '[QUEUE_EMPTY] - All actionable agent tasks have been fully cleared.'
FIELD = re.compile(r'^(\s*)- (\w+) = (.*?)\s*$')


class Refused(Exception):
    """The server refused an event the document declares: a button's own refusal, in its words."""


# What Server.call answers a 304 with: the text the caller holds is still the document's.
NOT_MODIFIED = object()


class Server:
    """An Overseer server the trackers are reached through, as the account whose key it holds:
    OVERSEER_URL, and OVERSEER_KEY_FILE, the file the key is kept in - read here and sent only to
    the server, never printed or passed on. The server's errors are sentences naming no path or
    secret, so they are shown as they come."""

    def __init__(self, url, key_file):
        self.url = url.rstrip('/')
        if not key_file or not Path(key_file).is_file():
            sys.exit('OVERSEER_URL names a server, but OVERSEER_KEY_FILE names no file holding the key to reach it with')
        self._key = Path(key_file).read_text(encoding='utf-8').strip()
        self._me = None
        self._people = None

    @classmethod
    def from_environment(cls):
        url = os.environ.get('OVERSEER_URL')
        return cls(url, os.environ.get('OVERSEER_KEY_FILE')) if url else None

    def call(self, method, route, query=None, body=None, refusable=False, tagged=False):
        """One request, answered as JSON; a refusal stops the command, saying what was refused -
        or, `refusable`, a 422 is raised as Refused, for the caller to take as an answer. A 304,
        which only a read naming the version it holds gets, is answered NOT_MODIFIED. `tagged`
        answers (JSON, ETag) instead, the tag unquoted, or None when the server sends none."""
        import gzip
        import urllib.parse
        url = f'{self.url}{route}' + (f'?{urllib.parse.urlencode(query)}' if query else '')
        data = json.dumps(body).encode('utf-8') if body is not None else None
        request = urllib.request.Request(url, data=data, method=method, headers={
            'Authorization': f'Bearer {self._key}', 'Accept-Encoding': 'gzip',
            **({'Content-Type': 'application/json'} if data is not None else {})})
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:
                raw = answer.read()
                if answer.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.decompress(raw)
                tag = answer.headers.get('ETag')
        except urllib.error.HTTPError as e:
            if e.code == 304:
                return (NOT_MODIFIED, None) if tagged else NOT_MODIFIED
            try:
                raw = e.read()
                if e.headers.get('Content-Encoding') == 'gzip':
                    raw = gzip.decompress(raw)
                said = json.loads(raw.decode('utf-8')).get('error', '')
            except (ValueError, OSError):
                said = ''
            if refusable and e.code == 422:
                raise Refused(said) from None
            sys.exit(f'the server refused {method} {route}: {e.code} {said}'.rstrip())
        except urllib.error.URLError as e:
            sys.exit(f'the server at {self.url} cannot be reached: {e.reason}')
        parsed = json.loads(raw.decode('utf-8')) if raw else None
        if tagged:
            return parsed, tag.strip().removeprefix('W/').strip('"') if tag else None
        return parsed

    def source(self, name):
        """A document's text and version, and `parts`: the part files its lists keep their entries
        in, by name (overseer:histparts). With OVERSEER_CACHE, the copy kept there names its tag
        and the server answers 304 while the text, and which parts there are, are still those - a
        few hundred bytes, where a tracker is most of a megabyte; a server that sends no 304 is
        just read in full. The tag is the answer's ETag, not its version: for a document with
        parts the server folds the part names into the ETag, and a `since` naming the plain
        version gets the whole answer every time. A copy kept before tags were, or from a server
        that sends no ETag, names its version - the ETag of a document without parts. The copy
        keeps the `bases` the server named too - None where it named none - since a 304 hands it
        back in place of the answer; a copy kept before it did is read again whole, else a 304
        would read as a server too old to name them (bases-cache)."""
        copy = self._copy(name)
        held = None
        if copy:
            try:
                held = json.loads(copy.read_text(encoding='utf-8'))
                if not (all(isinstance(held.get(k), str) for k in ('document', 'version', 'text'))
                        and isinstance(held.get('tag', ''), str) and isinstance(held.get('parts', {}), dict)
                        and 'bases' in held):
                    held = None
            except (OSError, ValueError, AttributeError):
                held = None
        if held:
            held.setdefault('parts', {})
            held.setdefault('tag', held['version'])
        query = {'document': name, **({'since': held['tag']} if held else {})}
        answer, tag = self.call('GET', '/v1/source', query, tagged=True)
        if answer is NOT_MODIFIED:
            return held
        answer.setdefault('parts', {})
        # None where the server names no bases: a held copy answers the same.
        answer.setdefault('bases', None)
        answer['tag'] = tag or answer.get('version')
        if copy and isinstance(answer.get('version'), str) and isinstance(answer['tag'], str):
            self._keep(copy, answer)
        return answer

    def _copy(self, name):
        """Where the copy of a document is kept: under OVERSEER_CACHE, in a folder of this server's
        own - a hash of its address, so two servers never share a copy - by the document's name.
        Every loop and account on the machine shares it: the server refuses a reader before it
        compares versions, so a copy gets no one past a refusal."""
        folder = os.environ.get('OVERSEER_CACHE')
        if not folder:
            return None
        # A library document's name holds a `:` - `library:projects/...` - which Windows refuses in a
        # file name; no document name holds a `~`.
        parts = [p.replace(':', '~') for p in name.replace('\\', '/').split('/') if p not in ('', '.', '..')]
        server = hashlib.sha256(self.url.encode('utf-8')).hexdigest()[:16]
        return Path(folder, server, *parts[:-1], parts[-1] + '.json') if parts else None

    @staticmethod
    def _keep(copy, answer):
        """Write a copy whole or not at all: several loops on a machine read and write these, so
        it goes to a file of its own first and is put in place in one step."""
        try:
            copy.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=copy.parent, suffix='.tmp',
                                             delete=False) as f:
                json.dump({k: answer[k] for k in ('document', 'version', 'tag', 'parts', 'text', 'bases')}, f)
            os.replace(f.name, copy)
        except OSError:
            # A copy not kept costs the next read its text, nothing more.
            try:
                os.unlink(f.name)
            except (OSError, NameError):
                pass

    def documents(self):
        return self.call('GET', '/documents').get('documents', [])

    def set(self, name, address, value):
        return self.call('POST', '/v1/node', {'document': name, 'address': address}, {'value': value})

    def append(self, name, address, fields):
        return self.call('POST', '/v1/append', {'document': name, 'address': address}, {'fields': fields})

    def event(self, name, address, event):
        """Press something the document declares - the template's claim button."""
        return self.call('POST', '/v1/event', {'document': name, 'address': address}, {'event': event}, refusable=True)

    def me(self):
        """The username the key acts as - who the comments it adds are by."""
        return self.account()['username']

    def account(self):
        """The account the key acts as, as /account/me answers: its username and display name."""
        if self._me is None:
            self._me = self.call('GET', '/account/me')
        return self._me

    def people(self, t):
        """Everyone the server keeps an account for, as (username, display name): the directory it
        writes at its root (overseer's people.rs), as tracker `t` mounts it - `mount people` in its
        project, which is how a document reaches it; the document API names no file at the root.
        Read once. A tracker that mounts none, or a server that keeps none, gives only the account
        the key acts as: a mention of it still counts."""
        if self._people is None:
            found = []
            try:
                answer = self.call('GET', '/v1/node', {'document': t.name, 'address': f'{t.root()}/people/People'},
                                   refusable=True)
                for entry in (answer or {}).get('node', {}).get('children', []):
                    said = {c.get('name'): written(c) for c in entry.get('children', [])}
                    if said.get('tag'):
                        found.append((said['tag'], said.get('name') or ''))
            except (SystemExit, Refused, AttributeError):
                found = []
            me = self.account()
            if not any(tag == me['username'] for tag, _ in found):
                found.append((me['username'], me.get('name') or ''))
            self._people = found
        return self._people

    def kept_file(self, name, path):
        """The bytes of a plain file kept beside a document (overseer:definition-files). Asked for
        without call's Accept-Encoding, so that a file which is gzip itself comes as it is kept."""
        import urllib.parse
        request = urllib.request.Request(
            f'{self.url}/v1/file?{urllib.parse.urlencode({"doc": name, "path": path})}',
            headers={'Authorization': f'Bearer {self._key}'})
        try:
            with urllib.request.urlopen(request, timeout=120) as answer:
                return answer.read()
        except urllib.error.HTTPError as e:
            try:
                said = json.loads(e.read().decode('utf-8'))['error']
            except (ValueError, OSError, KeyError, TypeError):
                said = None
            # Overseer's own refusal is JSON; a bare 404 is a server that has no such route.
            if e.code == 404 and said is None:
                sys.exit(f'the server has no /v1/file to give {path}: it is too old to keep files beside a tracker')
            if e.code == 404:
                sys.exit(f'the server keeps no file {path} beside {name}')
            sys.exit(f'the server would not give {path}: {e.code} {said or ""}'.rstrip())
        except (urllib.error.URLError, OSError) as e:
            sys.exit(f'the server at {self.url} cannot be reached: {getattr(e, "reason", e)}')

    def bridge(self, name, command, args):
        """One of the page's own commands - the images, which the document API has no route for."""
        return self.call('POST', f'/api/{command}', None, {'document': name, 'args': args})


def written(node):
    """A string node's value as /v1/node answers it: what it works out to, where it is computed."""
    given = node.get('parameters') or {}
    value = given.get('_computed_value') or given.get('value') or {}
    return value.get('String') if isinstance(value, dict) else None


# How the server is to be told a field's value: its type, by the field's name in the templates;
# anything not named is text.
TYPES = {'added': 'Timestamp', 'at': 'Timestamp', 'finished_at': 'Timestamp', 'touched_at': 'Timestamp',
         'points': 'Integer', 'read': 'Integer', 'written': 'Integer', 'output': 'Integer', 'turns': 'Integer',
         'lines': 'Integer', 'cost': 'Float', 'minutes': 'Float', 'x': 'Float', 'y': 'Float', 'working': 'Boolean', 'pinned': 'Boolean',
         'wanted': 'Boolean'}
# What a field is when it says nothing of its own - the template's - written to take a value out.
DEFAULTS = {'stage': 'filed', 'complexity': UNASSIGNED, 'standing': 'proposed'}


def typed(name, written):
    """A value as the server takes it, from the way this file writes it: a quoted text, or a
    number as it is; None is the template's own."""
    kind = TYPES.get(name, 'String')
    if written is None:
        return {kind: DEFAULTS.get(name, '')} if kind == 'String' else {kind: False} if kind == 'Boolean' else {kind: 0}
    text = value_of(written)
    if kind == 'Integer':
        return {kind: int(float(text))}
    if kind == 'Float':
        return {kind: float(text)}
    if kind == 'Boolean':
        return {kind: text == 'true'}
    return {kind: text}


def open_tracker(doc):
    """The tracker a --doc names: a document of the server OVERSEER_URL names."""
    if not doc:
        sys.exit('no tracker: give its name on the server with --doc, or in OVERSEER_TRACKER')
    server = Server.from_environment()
    if server is None:
        sys.exit(f'no tracker {doc}: trackers are on an Overseer server, and no OVERSEER_URL names one')
    return Tracker(doc, server)


def access(doc):
    """For a loop: whether the account the key acts as may work the tracker, asked before a session
    is run as it (item rww3) - as one line of JSON. Asked of the server without reading the tracker,
    which is refused to an account it is not shared with. A server that cannot be reached, or fails,
    is no answer, and stops the command as ever."""
    server = Server.from_environment()
    if not doc or server is None:
        sys.exit('no tracker to ask about: --doc names it, and OVERSEER_URL its server')
    try:
        me = server.me()
    except SystemExit as e:
        # The key itself refused: revoked, or its account gone.
        if not re.search(r': 40[13]\b', str(e)):
            raise
        print(json.dumps({'account': None, 'edit': False, 'text': False}))
        return
    try:
        said = server.bridge(doc, 'access', {})['result']
    except SystemExit as e:
        # What is not shared with an account is answered as what is not there.
        if ': 404 no document' not in str(e):
            raise
        said = {'can': None, 'source': None}
    # A server from before `source` says nothing of the text, which is then left to the session.
    print(json.dumps({'account': me, 'edit': said.get('can') == 'edit',
                      'text': 'source' not in said or bool(said['source'])}))


def check_template_version(version, name):
    """Stop, in one line naming both, where the server's project template is not a version this
    tracker.py knows: a newer one wants a newer AgentLoop, an older one a newer Overseer."""
    if version in TEMPLATE_VERSIONS:
        return
    known = (f'{TEMPLATE_VERSIONS[0]}-{TEMPLATE_VERSIONS[-1]}' if len(TEMPLATE_VERSIONS) > 1
             else str(TEMPLATE_VERSIONS[0]))
    if version is not None and version > TEMPLATE_VERSIONS[-1]:
        sys.exit(f"the server's project template ({name}) is version {version}; this AgentLoop knows "
                 f'{known}: update AgentLoop')
    said = f'version {version}' if version is not None else 'from before template versions'
    sys.exit(f"the server's project template ({name}) is {said}; this AgentLoop knows {known}: "
             "update the server's Overseer")


class Tracker:
    def __init__(self, path, server=None):
        self.server = server
        if server:
            # A document of the server, by its name there: read as written, written field by field.
            answer = server.source(str(path).replace('\\', '/'))
            self.name = answer['document']
            self.path = Path(self.name)
            raw = answer['text']
            self.parts = answer.get('parts') or {}
            # None where the server is older than the one that names them.
            self.bases = answer.get('bases')
        else:
            # Text given whole - a test's - read for its stages and complexities: never written.
            self.name = None
            self.path = Path(path)
            raw = self.path.read_bytes().decode('utf-8')
            self.parts = {}
            self.bases = []
        self.lines = raw.replace('\r\n', '\n').split('\n')
        self._others = {}
        self._closed = None

    def reload(self):
        """Read the tracker again from the server, after a write that this text does not show."""
        answer = self.server.source(self.name)
        self.lines = answer['text'].replace('\r\n', '\n').split('\n')
        self.parts = answer.get('parts') or {}
        self._closed = None

    def closed(self):
        """Every closed item, as (where, first line, last line, fields): those History holds in the
        tracker's own text, then those it keeps in part files, a week to each, in the order the
        server names them (overseer:listparts). `where` is the text an entry is in - this tracker,
        or a part read as one - for its lines mean nothing in any other. Each part is read through
        Server.source, so with OVERSEER_CACHE a past week is a 304. Read once, and only when asked
        for: only what reads a closed item needs the parts."""
        if self._closed is None:
            found = [(self, *e) for e in self.entries('History')]
            for name in self.parts.get('History', []):
                part = Tracker(name, self.server)
                if part.header('History') is not None:
                    found += [(part, *e) for e in part.entries('History')]
            self._closed = found
        return self._closed

    def root_of(self, at):
        """The name of the top-level node line `at` is in - `project`, `features` - the first step
        of an address there."""
        for i in range(at, -1, -1):
            line = self.lines[i]
            if line and not line[0].isspace() and not line.startswith(('//', '}')):
                m = re.match(r'(?:<[^>]*>|[\w-]+)\s+([\w-]+)', line)
                if m:
                    return m.group(1)
        sys.exit(f'no top-level node above line {at + 1} of {self.path.name}')

    def root_line(self, required=True):
        """The index of the root's line - `<projects/project_template.os/project> project (...) {` -
        the first line at column 0 that is not blank, a comment or a closing brace, past any
        top-level `context <name> { ... }` a document may set before its root, as a backdrop's
        theme (item trackerbase). None for a document with no root, unless `required`."""
        i = 0
        while i < len(self.lines):
            line = self.lines[i]
            if not line or line[0].isspace() or line.startswith(('//', '}')):
                i += 1
                continue
            if re.match(r'context\s', line):
                opens = line.rstrip().endswith('{')
                if opens:
                    i = next((k for k in range(i + 1, len(self.lines)) if self.lines[k].rstrip() == '}'),
                             len(self.lines))
                i += 1
                continue
            return i
        if not required:
            return None
        sys.exit(f'no top-level node in {self.path.name}')

    def root(self):
        """The name of the document's top-level node - `project` - where a list the document has not
        written yet is addressed from."""
        return self.root_of(self.root_line())

    def address_at(self, top):
        """The address of the entry whose first line is `top`: `project/Items/[parser]`."""
        for name in ('Items', 'History', 'Features', 'Discussion', 'Rules'):
            start = self.header(name)
            if start is None:
                continue
            _, end, _ = self.span(name)
            if start < top < end:
                handle = self.fields(top, next(k for k in range(top, end + 1)
                                               if self.lines[k] == self.lines[top][:-3] + '}')).get('handle')
                return f'{self.root_of(start)}/{name}/[{handle}]'
        sys.exit(f'line {top + 1} of {self.path.name} is in no list of entries')

    def append_entry(self, name, fields):
        """A new entry at the end of a top-level list, from fields as this file writes them. A list
        the template declares is there to append to before the document writes any of it - a first
        feature - and is addressed from the document's root until then."""
        start = self.header(name)
        root = self.root() if start is None else self.root_of(start)
        self.server.append(self.name, f'{root}/{name}', {k: typed(k, v) for k, v in fields.items()})
        self.reload()

    @property
    def project(self):
        """The project's name, as other trackers name it: the document's, without .os."""
        return self.path.stem

    def other(self, project):
        """Another project's tracker - the document of that name beside this one - read once. Every
        tracker in the folder is open to every other: to read, to wait on, and to file into."""
        if project == self.project:
            return self
        if project not in self._others:
            if not re.fullmatch(r'[a-z0-9_-]+', project or ''):
                sys.exit(f'no project {project!r}: a project is named as its tracker is, without .os')
            if project not in self.neighbours():
                sys.exit(f'no project {project}; the projects beside this one are {", ".join(self.neighbours())}')
            path = self.path.parent / f'{project}.os'
            self._others[project] = Tracker(path.as_posix(), self.server)
        return self._others[project]

    def neighbours(self):
        """The other projects whose trackers are beside this one: the documents in its folder on the
        server that the account may read. A project's name has no dot, so a project's definition
        beside its tracker, `<name>.project.os` (agentloop:doc-read), is no project of its own."""
        if not hasattr(self, '_beside'):
            folder = self.path.parent.as_posix()
            self._beside = sorted(Path(n).stem for n in self.server.documents()
                                  if n.endswith('.os') and Path(n).parent.as_posix() == folder
                                  and re.fullmatch(r'[a-z0-9_-]+', Path(n).stem))
        return [p for p in self._beside if p != self.project]

    def resolve(self, handle):
        """(tracker, handle) for a handle, which may name another project's item as project:handle."""
        if ':' in handle:
            project, own = handle.split(':', 1)
            return self.other(project), own
        return self, handle

    def peek(self, handle):
        """As resolve, but (None, handle) for a project that is not there, rather than stopping:
        a tracker naming a project since removed still reads."""
        if ':' not in handle:
            return self, handle
        project, own = handle.split(':', 1)
        if project != self.project and not (re.fullmatch(r'[a-z0-9_-]+', project)
                                            and project in self.neighbours()):
            return None, own
        return self.other(project), own

    def handles(self):
        """Every handle in this tracker, open or closed."""
        return ({f.get('handle') for _, _, f in self.items()} | {f.get('handle') for *_, f in self.closed()}) - {None}

    def is_open(self, handle):
        """Whether a handle - this project's, or project:handle - names an item still open."""
        t, own = self.peek(handle)
        return t is not None and own in {f.get('handle') for _, _, f in t.items()}

    def knows(self, handle):
        """Whether a handle names an item, open or closed, here or - as project:handle - beside."""
        t, own = self.peek(handle)
        return t is not None and own in t.handles()

    def header(self, name):
        """The line a top-level list starts on, or None. A tracker writing the whole project has
        `list Items (entry=<Item>, ...) {`; one inheriting the project template holds only the
        entries, `- Items {` - or `- Items { }`, empty on one line, as a save writes it. A part file
        holds one list at its top, with nothing of the template's: `list History {`. And the server,
        appending to a list the template declares and the document has not written yet - a first
        feature - writes it so inside the root, `    list Features {`."""
        for i, line in enumerate(self.lines):
            own = line.strip()
            if (own.startswith(f'list {name} (')
                    or own in (f'- {name} {{', f'- {name} {{ }}', f'list {name} {{', f'list {name} {{ }}')):
                return i
        return None

    def span(self, name):
        """Where a list starts and ends, and its indent. Found at whatever depth it sits - Items and
        History are each inside an unnamed tab - and ended by the brace at its own indent; a list
        written empty on one line starts and ends there."""
        start = self.header(name)
        if start is None:
            sys.exit(f'no list {name} in {self.path.name}')
        indent = indent_of(self.lines[start])
        if self.lines[start].rstrip().endswith('{ }'):
            return start, start, indent
        end = next(i for i in range(start + 1, len(self.lines)) if self.lines[i] == indent + '}')
        return start, end, indent

    def base(self):
        """The file of the template this tracker inherits - `projects/project_template.os`, from its
        root `<projects/project_template.os/project> project (...) {` - or None if it holds the
        whole project itself."""
        at = self.root_line(required=False)
        line = self.lines[at] if at is not None else ''
        m = re.match(r'<([^<>]+?\.os)/[^<>]*>', line)
        return m.group(1) if m else None

    def base_tracker(self):
        """The template this tracker inherits, as the server hands it out: the `library:` name its
        answer lists among `bases`, read through Server.source - so a 304 while it is unchanged -
        and checked to be a version this tracker.py knows."""
        ref = self.base()
        if self.bases is None:
            sys.exit(f'{self.path.name} inherits {ref}, and the server at {self.server.url} is too old to hand '
                     'out the templates a document inherits: update its Overseer')
        name = LIBRARY_PREFIX + ref
        if name not in self.bases:
            sys.exit(f'{self.path.name} inherits {ref}, which the server does not have among its library templates')
        base = Tracker(name, self.server)
        check_template_version(base.template_version(), base.path.name)
        return base

    def template_version(self):
        """The `template_version` a template says it is - `int template_version (hidden=true) = 1` -
        or None where it says none, as templates older than the field do."""
        for line in self.lines:
            m = re.match(r'\s*int template_version\b.*=\s*(\d+)\s*$', line)
            if m:
                return int(m.group(1))
        return None

    def declares(self, name):
        """Whether the template this tracker inherits declares a top-level list `name` - Items,
        History, Labels, Features - so that a tracker writing no line of it still has it, empty.
        A tracker holding the whole project, or a template without the list, does not."""
        if not self.base():
            return False
        if not hasattr(self, '_base'):
            self._base = self.base_tracker()
        return self._base.header(name) is not None

    def entries(self, name):
        """The entries of a top-level list, as (first line, last line, fields). A list the tracker
        has not written yet but its template declares - a new project's History or Labels - has
        none; one declared nowhere stops, so a wrong name or document is not read as empty."""
        if self.header(name) is None and self.declares(name):
            return []
        start, end, _ = self.span(name)
        return [(i, j, self.fields(i, j)) for i, j in self.braces(start, end)]

    def braces(self, start, end):
        """The entries between a list's two lines, each as (first line, last line): `- {` and the
        brace that closes it at the same indent. The indent is the first entry's, whatever it is -
        the server has written a week's entries at the depth they had in Items."""
        first = next((i for i in range(start + 1, end) if self.lines[i].strip() == '- {'), None)
        if first is None:
            return []
        own = indent_of(self.lines[first])
        found, i = [], first
        while i < end:
            if self.lines[i] == own + '- {':
                j = next(k for k in range(i, end) if self.lines[k] == own + '}')
                found.append((i, j))
                i = j
            i += 1
        return found

    def fields(self, top, bottom):
        """An entry's own fields: the lines at its own field indent. The comments and session
        records nested in it have fields too - a session's points among them - and they are not
        the entry's. The indent is the shallowest any field in it has, not one step in from the
        entry's brace: the language does not depend on indentation, and the server has moved an
        entry into History with the deeper indent it had in Items."""
        found = [m for m in map(FIELD.match, self.lines[top + 1:bottom]) if m]
        own = min((m.group(1) for m in found), key=len, default='')
        return {m.group(2): value_of(m.group(3)) for m in found if m.group(1) == own}

    def block(self, top, bottom, header):
        """Where a block directly under line `top` starts and ends - `div Talk {` and the brace at
        its indent that closes it - or None. A block written empty on one line, `list Comments { }`,
        starts and ends there. It is the shallowest block of that header between the two lines,
        whatever its indent: an entry's insides are not always one step in from its brace."""
        named = [i for i in range(top + 1, bottom) if self.lines[i].lstrip().startswith(header + ' ')]
        if not named:
            return None
        at = min(named, key=lambda i: len(indent_of(self.lines[i])))
        own = indent_of(self.lines[at])
        if self.lines[at].rstrip().endswith('}'):
            return at, at
        return at, next(i for i in range(at + 1, bottom) if self.lines[i] == own + '}')

    def nested(self, top, bottom, kind):
        """The entries of a list an entry holds in a div - its comments, or its sessions - each as
        its fields, in order."""
        div, name, _ = kind
        outer = self.block(top, bottom, f'div {div}')
        inner = outer and self.block(outer[0], outer[1], f'list {name}')
        if not inner:
            return []
        return [self.fields(i, j) for i, j in self.braces(*inner)]

    def add_nested(self, top, bottom, kind, values):
        """Add an entry at the end of a list the entry at `top` holds. The template gives every entry
        its folds and their lists, so the list is there to append to whether or not the document
        has written it yet."""
        div, name, order = kind
        self.server.append(self.name, f'{self.address_at(top)}/{div}/{name}',
                           {k: typed(k, values[k]) for k in order if k in values})
    def stages(self):
        return self.vocabulary('Stages')

    def complexities(self):
        return self.vocabulary('Complexities')

    def vocabulary(self, name):
        """A list of the project's own words - its stages, its complexities - which a tracker
        inheriting the project template leaves to the template."""
        if self.header(name) is None and self.base():
            if not hasattr(self, '_base'):
                self._base = self.base_tracker()
            return self._base.vocabulary(name)
        start, end, _ = self.span(name)
        return [m.group(1) for l in self.lines[start:end] for m in [re.match(r'\s*- tag = "([^"]*)"', l)] if m]

    def labels(self):
        return [e[2].get('tag') for e in self.entries('Labels')]

    def flag_words(self):
        """The project's flags, as its template declares them - none for a template without a
        Flags list, rather than stopping as vocabulary would."""
        if self.header('Flags') is None and not self.declares('Flags'):
            return []
        return self.vocabulary('Flags')

    def listed(self, name):
        """The entries of a list of the template's that a tracker may have no word of - Discussion,
        Features - as entries does: none where the tracker has not written it, whether or not its
        template declares it, so that a tracker made before the tab, or holding the whole project
        without it, still reads - and without reading the template to find out which."""
        if self.header(name) is None:
            return []
        return self.entries(name)

    def topics(self):
        """The Discussion tab's topics, as (first line, last line, fields)."""
        return self.listed('Discussion')

    def rules(self):
        """The Rules tab's rules, as (first line, last line, fields); none in a tracker that has
        written none, or whose template is older than the tab."""
        return self.listed('Rules')

    def names(self):
        """Every handle a new item or topic may not be given: those of the items, open or closed, of
        the topics and of the rules, which share one pool."""
        return (self.handles() | {f.get('handle') for *_, f in self.topics() + self.rules()}) - {None, ''}

    def features(self):
        """The Features tab's features, as (first line, last line, fields), each with its standing
        - the template's when it writes none - and the texts of its Detail fold among its fields."""
        found = []
        for top, bottom, f in self.listed('Features'):
            f.setdefault('standing', DEFAULTS['standing'])
            detail = self.block(top, bottom, 'div Detail')
            if detail and detail[0] != detail[1]:
                f.update({k: v for k, v in self.fields(*detail).items() if k in FEATURE_DETAIL})
            found.append((top, bottom, f))
        return found

    def items(self):
        found = []
        for top, bottom, f in self.entries('Items'):
            f.setdefault('stage', 'filed')
            f.setdefault('complexity', UNASSIGNED)
            f.setdefault('flags', '')
            found.append((top, bottom, f))
        return found

    def item(self, handle):
        hits = [e for e in self.items() if e[2].get('handle') == handle]
        if not hits:
            finished = any(f.get('handle') == handle for *_, f in self.closed())
            sys.exit(f'{handle} is finished - History is not an agent\'s to change' if finished
                     else f'no open item {handle}')
        if len(hits) > 1:
            sys.exit(f'{handle} is on the open list {len(hits)} times - tell the owner rather than guess')
        return hits[0]

    def set_field(self, handle, name, value):
        """Write a field of an open item; None gives it the template's own value."""
        top, _, _ = self.item(handle)
        self.server.set(self.name, f'{self.address_at(top)}/{name}', typed(name, value))


# Escaped as Overseer's own writer escapes a string (escape_string in src-tauri/src/file_ops.rs),
# so a value written here reads the same to its parser, and the owner's next save writes the
# same bytes back. A note about C++ or Windows paths needs both quotes and backslashes.
ESCAPES = {'\\': '\\\\', '"': '\\"', '\n': '\\n', '\r': '\\r', '\t': '\\t'}
UNESCAPES = {'n': '\n', 'r': '\r', 't': '\t', '"': '"', '\\': '\\'}


def quoted(text):
    return '"' + ''.join(ESCAPES.get(c, c) for c in text) + '"'


def value_of(written):
    """A field's value as its line writes it: a string unquoted and unescaped, a number as it is, and
    `null` - which a page emptying a field once wrote, `- flags = null` - as nothing, not the word."""
    if written == 'null':
        return ''
    return unescape(written[1:-1]) if written.startswith('"') and written.endswith('"') else written


def indent_of(line):
    return line[:len(line) - len(line.lstrip())]


def now():
    """The time as the tracker writes one: UTC, to the microsecond, as `file` dates an item."""
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def unescape(text):
    """The other half of quoted, as Overseer's parser reads a string: an escape nobody defined
    keeps both of its characters."""
    out, i = [], 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text):
            out.append(UNESCAPES.get(text[i + 1], text[i:i + 2]))
            i += 2
        else:
            out.append(text[i])
            i += 1
    return ''.join(out)


def split(text):
    return [t.strip() for t in (text or '').split(',') if t.strip()]


def open_parts(t, handle, items=None):
    """The open items whose parent an item is. `items` is the open list, when the caller has it."""
    items = [f for _, _, f in t.items()] if items is None else items
    return [g['handle'] for g in items if g.get('parent') == handle]


def ancestors(t, handle):
    """An item's parent, its parent's parent, and so on up - each open, since an item cannot be
    finished while a part of it is open."""
    parents = {f.get('handle'): f.get('parent') for _, _, f in t.items()}
    found = []
    while parents.get(handle) and parents[handle] not in found:
        handle = parents[handle]
        found.append(handle)
    return found


def waiting_on(t, item, items=None):
    """What an item still waits on: each handle in its after list that names an open item - in this
    tracker, or as project:handle in another's - and then its open parts. An item comes after its
    parts without naming them: it is done by doing them, so a loop that took it first would have
    nothing to do on it but what its parts already hold."""
    after_ = [h for h in split(item.get('after')) if t.is_open(h)]
    return after_ + [h for h in open_parts(t, item.get('handle'), items) if h not in after_]


def flagged(item, flag):
    return flag in split(item.get('flags'))


def held(item):
    """The flags that hold an item for a person, if it has any."""
    return [flag for flag in HELD if flagged(item, flag)]


#: What a mention ends at: a name followed by a letter, a digit, `-` or `_` is a longer name.
NAME_GOES_ON = re.compile(r'[\w-]')

#: What may stand between and after the mentions a comment ends with: spaces, commas and closing
#: punctuation - `... rework it. @Zombo Bot`, `@a, @b.` (item assign-bot).
TRAILING = set(' \t\r\n,.;:!?)]}\'"')

ICON = re.compile(r'<icon=[^<>]*>')
PUNCTUATION = set('!"#$%&\'()*+,-./:;<=>?@[\\]^_`{|}~')


def plain(name):
    """A display name with its markup taken out, as Overseer's `people::plain` takes it out - the
    two must agree, as a mention is of the name the page shows: `<color=... | x>` and
    `<motion=... | x>` are `x`, a `<#key>` its key, an icon nothing, and the marks of bold, italic,
    strikethrough and code go - an underscore only where it opens or closes a word."""
    chars = ICON.sub(' ', name)
    out, i = [], 0
    while i < len(chars):
        c = chars[i]
        if c == '\\' and i + 1 < len(chars) and chars[i + 1] in PUNCTUATION:
            out.append(chars[i + 1])
            i += 2
            continue
        if c == '<':
            end = chars.find('>', i)
            if end >= 0:
                tag = chars[i + 1:end]
                taken = None
                for prefix in ('color=', 'motion='):
                    if tag.startswith(prefix):
                        inner = tag[len(prefix):]
                        taken = plain(inner[inner.index('|') + 1:]) if '|' in inner else None
                        break
                else:
                    if tag.startswith('#'):
                        taken = tag[1:]
                if taken is not None:
                    out.append(taken)
                    i = end + 1
                    continue
        inside_a_word = 0 < i < len(chars) - 1 and chars[i - 1].isalnum() and chars[i + 1].isalnum()
        if c in '*~`' or (c == '_' and not inside_a_word):
            i += 1
            continue
        out.append(c)
        i += 1
    return ' '.join(''.join(out).split())


def mentions(text, people):
    """The mentions in a text, in order, as (where the @ is, where the name ends, usernames): `@`
    and an account's display name, plain, or its username, whatever the case. The longest name
    that fits is the one meant - `@Zombo Bot` before `@Zombo` - and two accounts it names alike are
    both meant. An @ inside a word - an address - is no mention."""
    names = sorted({(n.lower(), tag) for tag, name in people for n in (tag, plain(name)) if n},
                   key=lambda nt: -len(nt[0]))
    found, low = [], text.lower()
    for at in (m.start() for m in re.finditer('@', text)):
        if at and NAME_GOES_ON.match(text[at - 1]):
            continue
        fits = [(n, tag) for n, tag in names if low.startswith(n, at + 1)
                and not NAME_GOES_ON.match(text[at + 1 + len(n):at + 2 + len(n)] or ' ')]
        if fits:
            longest = len(fits[0][0])
            found.append((at, at + 1 + longest, sorted({tag for n, tag in fits if len(n) == longest})))
    return found


def trailing(text, people):
    """The accounts a text ends by mentioning: the run of mentions with nothing after them but
    spaces, commas and closing punctuation. A mention in the middle of a text is not one."""
    named, end = [], len(text)
    found = mentions(text, people)
    while True:
        while end and text[end - 1] in TRAILING:
            end -= 1
        last = next((m for m in found if m[1] == end), None)
        if not last:
            return named
        named += [tag for tag in last[2] if tag not in named]
        end = last[0]


def by_bot(comment):
    """Whether a comment was written by a loop's session: tracker.py signs those with the model
    as their status (`comment`). A person's has none."""
    return bool(comment.get('status'))


def last_said(t, top, bottom):
    """The last comment on an item not written by a loop's session, or None."""
    return next((c for c in reversed(t.nested(top, bottom, TALK)) if not by_bot(c)), None)


def bots(item, said, people):
    """The accounts an item is for: its `for` column, `assignee`, when that names one, and nothing
    else (item for-col). Otherwise, by mentions (item assign-bot): those its title mentions,
    anywhere, and those the last comment not by a loop ends by mentioning - `said`'s body. Empty
    when it is for any loop. A later comment of a person's, mentioning no one at its end, hands it
    back to all - an item with no assignee, that is: the column is set on purpose, and only the
    column takes it back."""
    if item.get('assignee'):
        return [item['assignee']]
    named = [tag for *_, tags in mentions(item.get('title', ''), people) for tag in tags]
    named += trailing(said or '', people)
    return list(dict.fromkeys(named))


def claimed(item):
    """Whether an agent loop is working on an item: the template's hidden `working`."""
    return item.get('working') == 'true'


def leave_alone(item, handle):
    """Refuse to touch an item that is waiting on a person, saying why."""
    if item['stage'] in OWNERS:
        sys.exit(f'{handle} is at {item["stage"]}, waiting on a person - leave it')
    if item['stage'] == PARTS:
        sys.exit(f'{handle} is at {PARTS}, waiting on its open parts - leave it')
    if held(item):
        sys.exit(f'{handle} is flagged {", ".join(held(item))}, waiting on a person - leave it')


def tags_suit(rule, f):
    """Whether an item has every tag the rule requires, and none it excludes (item account-tag-rules)."""
    tags = set(split(f.get('labels')))
    return tags.issuperset(rule.get('require') or []) and tags.isdisjoint(rule.get('exclude') or [])


def level_suits(rule, f):
    """Whether an item's complexity is one of the rule's `levels` (item worker-levels), one with no
    complexity yet being unassigned. A rule without `levels` takes any."""
    return rule.get('levels') is None or (f.get('complexity') or UNASSIGNED) in rule['levels']


def may_take(rule, f):
    """Whether a worker with this rule may take an item, by its tags and its level. An empty rule
    takes anything."""
    return tags_suit(rule, f) and level_suits(rule, f)


def kept_by(rules, f):
    """What of an item keeps it from every worker with one of these rules, none of which may take
    it: ['tags'], ['level'], or both - when each alone would, or only the two together do. Empty
    with no rules, when it is no worker being free that keeps it."""
    if not rules:
        return []
    by = [what for what, suits in (('tags', tags_suit), ('level', level_suits)) if not any(suits(r, f) for r in rules)]
    return by or ['tags', 'level']


def takers_of(args):
    """`--takers`, read: each worker the loop may be on to its rule, or None without the option."""
    given = getattr(args, 'takers', None)
    if given is None:
        return None
    try:
        rules = json.loads(given)
    except ValueError:
        rules = None
    if not isinstance(rules, dict) or not all(
            isinstance(rule, dict) and all(isinstance(rule.get(k, []), list) for k in ('require', 'exclude', 'levels'))
            for rule in rules.values()):
        sys.exit('--takers is JSON, each worker to its rule: {"<worker>": {"require": ["<tag>"], "exclude": ["<tag>"], "levels": ["<complexity>"]}}')
    return rules


class Queue:
    """The open items by stage, and those in ready, planning and filed split into what is free to
    take, what waits on another item - one in its after list, or one of its own open parts - and
    what a flag holds for a person. What is free comes in the order a loop takes it: every item
    flagged first, whatever its stage, before anything else - the owner flags one to have it done
    next, not merely sooner than its neighbours. Then, and among the flagged ones too, by stage;
    within a stage, those holding up the most other open items, then the fewest points. The sorts are stable, so the file's order holds among the rest. An item an agent
    loop has claimed is none of these: it is that loop's, whatever else it is.

    A worker with a manager passes the manager's username as `owner`: the items whose `owner` it is
    then come before everything flagged first - owned and first, owned, others' first, the rest.
    The script has no manager, so without `owner` the order is exactly the script's.

    An item for accounts - its `for` column, else those it mentions in its title, or at the end of
    its last comment not by a loop (`bots`) - is free only to a loop whose key signs in as one of them; to any other it is
    held for those accounts, in `others` as (stage, item, usernames), and is neither free nor taken
    by `--prefer`. The server's directory, and who the loop is - `me` - are asked of it only when
    some item has an assignee, or holds an @ where a mention would count; `names` gives each username's plain display
    name, for saying who an item is held for.

    With `assigned_only`, for a worker that takes only the items for its own account (item
    assigned-only), one for no one is held too, in `unassigned`, and `me` is always asked.

    With `takers`, the rules of the workers the loop may be on, by tags (item account-tag-rules) and
    by level (item worker-levels), an item none of them may take is held, in `tagged`; `allowed` gives the names of those that may, in the
    order given, by the item's handle, for each one free.

    An item with a sound in its conversation marked for transcription (REQUESTED) is none of these
    either, whoever it is for and flagged manual or not: it is `unheard`, held until a loop has
    written the transcript under the sound. One flagged asked stays `held`, and one at testing,
    later or parts is not in the queue at all: their sounds wait until the item is back."""

    def __init__(self, t, owner=None, assigned_only=False, takers=None):
        self.owner, self.takers = owner, takers
        entries = t.items()
        items = [f for _, _, f in entries]
        said = {id(f): (last_said(t, top, bottom) or {}).get('body', '') for top, bottom, f in entries}
        maybe = any(f.get('assignee') or '@' in f.get('title', '') or '@' in said[id(f)] for f in items)
        people = t.server.people(t) if maybe else []
        named_by = {id(f): bots(f, said[id(f)], people) for f in items}
        self.names = {tag: plain(name) or tag for tag, name in people}
        self.me = t.server.me() if assigned_only or any(named_by.values()) else None
        open_handles = {f.get('handle') for f in items}
        holds = {h: sum(h in split(f.get('after')) for f in items) for h in open_handles}
        self.by_stage = {}
        for f in items:
            self.by_stage.setdefault(f['stage'], []).append(f)

        def order(f):
            points = str(f.get('points', '1'))
            return -holds.get(f.get('handle'), 0), int(points) if points.isdigit() else 1

        # An item with a sound not yet transcribed waits for it, whoever it is for: what was said
        # is not known until it is heard. Its comments are read only where the text plays a sound.
        noisy = any(SOUND_HERE.search(line) for line in t.lines)
        deaf = {id(f) for top, bottom, f in entries
                if noisy and any(unheard_sounds(c.get('body', '')) for c in t.nested(top, bottom, TALK))}
        self.free, self.waiting, self.held, self.claimed, self.others, self.unheard = [], [], [], [], [], []
        self.unassigned, self.tagged, self.allowed = [], [], {}
        for stage in PRIORITY:
            for f in sorted(self.by_stage.get(stage, []), key=order):
                if claimed(f):
                    self.claimed.append((stage, f))
                elif id(f) in deaf and held(f) in ([], ['manual']):
                    # One for a person to work is heard all the same, so that what they said is on
                    # the page; transcribing moves nothing, and it is held again once heard. One
                    # flagged asked waits for the person's own answer (item voice-held-stages).
                    self.unheard.append((stage, f))
                elif held(f):
                    self.held.append((stage, f))
                elif waits := waiting_on(t, f, items):
                    self.waiting.append((stage, f, waits))
                elif (named := named_by[id(f)]) and self.me not in named:
                    self.others.append((stage, f, named))
                elif assigned_only and not named:
                    self.unassigned.append((stage, f))
                elif takers is not None and not (may := [w for w, rule in takers.items() if may_take(rule, f)]):
                    self.tagged.append((stage, f))
                else:
                    if takers is not None:
                        self.allowed[f['handle']] = may
                    self.free.append((stage, f))
        self.free.sort(key=lambda sf: self.rank(sf[1]))
        self.asked = sum(flagged(f, 'asked') for f in items)
        # However many items wait on a person, the queue is empty only when nothing is free:
        # questions piling up are no reason to stop working what can be worked.
        self.signal = EMPTY if not self.free else None


    def mine(self, f):
        """Whether an item is the worker's manager's: always false for a worker with none."""
        return bool(self.owner) and f.get('owner') == self.owner

    def rank(self, f):
        """What puts a free item ahead of the rest: the manager's, then flagged first."""
        return not self.mine(f), not flagged(f, 'first')


def queue(t, args):
    q = Queue(t, args.owner, args.assigned_only, takers_of(args))
    print('open items by stage: ' + ', '.join(f'{s} {len(q.by_stage.get(s, []))}' for s in t.stages() if s not in CLOSING))
    for stage, f in q.held:
        print(f'  held     {stage:8} {f["handle"]:16} flagged {", ".join(held(f))}')
    for stage, f, waits in q.waiting:
        print(f'  waiting  {stage:8} {f["handle"]:16} on {", ".join(waits)}')
    for stage, f in q.claimed:
        print(f'  claimed  {stage:8} {f["handle"]:16} an agent loop is working on it')
    for stage, f, named in q.others:
        print(f'  for      {stage:8} {f["handle"]:16} held for {", ".join(q.names.get(n, n) for n in named)}')
    for stage, f in q.unassigned:
        print(f'  no one   {stage:8} {f["handle"]:16} for no one, and only items for this account are taken')
    for stage, f in q.tagged:
        by = kept_by(q.takers.values(), f)
        print(f'  {"level" if by == ["level"] else "tags":8} {stage:8} {f["handle"]:16} [{f.get("labels", "")}] '
              f'{f.get("complexity") or UNASSIGNED}: no worker given may take it' + (f', by its {" and ".join(by)}' if by else ''))
    for stage, f in q.unheard:
        print(f'  unheard  {stage:8} {f["handle"]:16} waiting for its sounds to be transcribed')
    if q.me:
        print(f'this loop signs in as {q.names.get(q.me, q.me)} ({q.me}): ' +
              ('only items for it are its to take' if args.assigned_only
               else 'items mentioning it, or no one, are its to take'))
    print()
    if q.free:
        print('free to take, in the order a loop takes them ' +
              (f'(@ is owned by {args.owner}, the manager: those come before everything else; ' if args.owner else '(') +
              '! is flagged first, before anything else; then by '
              'stage, what holds up the most, the fewest points - past that, use '
              'judgement; ? is flagged discuss, for your thoughts only):')
        for stage, f in q.free:
            mark = '@' if q.mine(f) else '!' if flagged(f, 'first') else '?' if flagged(f, 'discuss') else ' '
            print(f' {mark}{stage:8} {f["handle"]:16} [{f.get("labels", "")}] {f.get("points", "1")} pts '
                  f'{f["complexity"]:10} {f.get("title", "")}')
    print(f'\nflagged asked: {q.asked}')
    if q.signal:
        print(q.signal)


def next_item(t, args):
    """For a loop: the item it takes next, or the signal that stops it, as one line of JSON.

    `--prefer` names the item a session asked to go on to with what it has read. It is taken if
    it is free to take - not waiting, not held for a person - and nothing flagged first is free
    while it is not: the owner's first comes before an agent's convenience - and so do the
    manager's items, when `--owner` names one. Otherwise the queue's own first, as if nothing had
    been asked."""
    q = Queue(t, args.owner, args.assigned_only, takers_of(args))
    # Who this loop is, and what is held for other bots, for the page to warn about an item
    # whose bot no loop runs: on the signal too, since a loop with nothing left is one to warn.
    bot = ({'me': q.me} if q.me else {}) | (
        {'others': [{'handle': f['handle'], 'bots': named, 'names': [q.names.get(n, n) for n in named]}
                    for _, f, named in q.others]} if q.others else {}) | (
        # And what --assigned-only held, for the loop to say why it has nothing to take.
        {'unassigned': [f['handle'] for _, f in q.unassigned]} if q.unassigned else {}) | (
        # And what the rules of --takers held, likewise, with what of each item keeps it (`kept_by`).
        {'tagged': [f['handle'] for _, f in q.tagged],
         'taggedBy': {f['handle']: kept_by(q.takers.values(), f) for _, f in q.tagged}} if q.tagged else {}) | (
        # And what waits for its sounds to be transcribed, for the loop to transcribe before it
        # takes an item - on the signal too, since those may be all there is.
        {'unheard': [f['handle'] for _, f in q.unheard]} if q.unheard else {}) | (
        # And the questions answered by a click, for the loop to lift their asked flags before it
        # takes an item (`answered`) - on the signal too, since those items may be all there is.
        {'answered': handles} if (handles := [h for h, _ in answered_by_click(t)]) else {}) | (
        # And the quick-add requests waiting to be filed, or dropped (item quick-add), by their
        # `added`, for the loop to file before it takes an item.
        {'inbox': waiting} if (waiting := [f.get('added', '') for f in waiting_requests(t)]) else {}) | (
        # And the rules whose time has come, for the loop to spawn before it takes an item (item
        # tracker-rules) - on the signal too, since what they spawn may be all there is.
        {'rules': due} if (due := rules_due(t)) else {})
    if q.signal:
        print(json.dumps({'signal': q.signal} | bot))
        return
    stage, f = q.free[0]
    wanted = next(((s, g) for s, g in q.free if g['handle'] == args.prefer), None) if args.prefer else None
    if wanted and q.rank(wanted[1]) == q.rank(f):
        stage, f = wanted
    # The workers given that may not take it, each with what of the item keeps it from them.
    barred = {w: kept_by([rule], f) for w, rule in (q.takers or {}).items() if not may_take(rule, f)}
    print(json.dumps({'handle': f['handle'], 'stage': stage, 'complexity': f['complexity'],
                      'flags': f['flags'], 'discuss': flagged(f, 'discuss'),
                      'points': f.get('points', '1'), 'title': f.get('title', ''),
                      'preferred': bool(args.prefer) and f['handle'] == args.prefer}
                     | ({'takers': q.allowed[f['handle']]} if f['handle'] in q.allowed else {})
                     | ({'barred': barred} if barred else {}) | bot))


#: How many closed parts, and closed siblings, `show` lists - the most recently closed. A large
#: item can have dozens; the nearest in time are the ones most likely to matter.
CLOSED_SHOWN = 10


def related(t, f, handle):
    """The items around one, as (relation, handle, stage, title): its parent, what it waits on,
    what waits on it, its parts and its siblings. Closed ones are among them, at the status they
    closed with - how a neighbour was done is often the best guide to this one - and a closed
    part or sibling only among the most recent CLOSED_SHOWN of each, with how many more there are."""
    opened = [g for _, _, g in t.items()]
    # An entry that reads with no handle names nothing: left out, so that one odd entry never
    # stands for the parent of every item that has none.
    opened = [g for g in opened if g.get('handle')]
    closed = sorted((g for *_, g in t.closed() if g.get('handle')), key=lambda g: g.get('finished_at', ''), reverse=True)
    known = {g['handle']: (g, g['stage']) for g in opened}
    for g in closed:
        known.setdefault(g['handle'], (g, g.get('status') or 'finished'))
    row = lambda rel, h: (rel, h, known[h][1], known[h][0].get('title', ''))
    rows, more = [], []
    if f.get('parent') and f['parent'] in known:
        rows.append(row('parent', f['parent']))
    for h in split(f.get('after')):
        if h in known:
            rows.append(row('after', h))
        elif ':' in h and (there := stage_and_title(t, h)):
            rows.append(('after', h, *there))
    rows += [row('holds up', g['handle']) for g in opened if handle in split(g.get('after'))]
    # And what other projects' items wait on this one - named there as project:handle.
    for project in t.neighbours():
        other = t.other(project)
        rows += [('holds up', f'{project}:{g["handle"]}', g['stage'], g.get('title', ''))
                 for _, _, g in other.items() if f'{t.project}:{handle}' in split(g.get('after'))]
    for rel, family in (('part', lambda g: g.get('parent') == handle),
                        ('sibling', lambda g: f.get('parent') and g.get('parent') == f.get('parent')
                         and g.get('handle') != handle)):
        rows += [row(rel, g['handle']) for g in opened if family(g)]
        ended = [g for g in closed if family(g)]
        rows += [row(rel, g['handle']) for g in ended[:CLOSED_SHOWN]]
        if len(ended) > CLOSED_SHOWN:
            more.append(f'and {len(ended) - CLOSED_SHOWN} {rel}s closed before those')
    return rows, more


def stage_and_title(t, handle):
    """(stage, title) of an item named here or as project:handle, open or closed; None if none is."""
    there, own = t.peek(handle)
    if there is None:
        return None
    for _, _, g in there.items():
        if g.get('handle') == own:
            return g['stage'], g.get('title', '')
    for *_, g in there.closed():
        if g.get('handle') == own:
            return g.get('status') or 'finished', g.get('title', '')
    return None


#: An item named in a comment, as the page draws it into a chip: <#handle>, or <#project:handle>.
MENTION = re.compile(r'<#([^<>\s]+)>')
#: An item, a Discussion topic or a feature named in a comment, as (mark, handle): <#handle> an
#: item, <:handle> a topic, <$HANDLE> a feature - the template's `items`, `topics` and `features`
#: vocabularies - each also as project:handle. Each has a mark of its own, so they are told apart
#: by it, though an item's and a topic's handles come from one pool.
MARKED = re.compile(r'<([#:$])([^<>\s]+)>')


def topic_title(t, handle):
    """The title of a Discussion topic named here or as project:handle; None if none is. A tracker
    that has written no Discussion list - no topic yet, or a template older than the tab - has none."""
    there, own = t.peek(handle)
    if there is None:
        return None
    return next((g.get('title', '') for *_, g in there.topics() if g.get('handle') == own), None)


def feature_title(t, handle):
    """The title of a feature named here or as project:handle; None if none is. Its handle is in
    capitals, and matched as written."""
    there, own = t.peek(handle)
    if there is None:
        return None
    return next((g.get('title', '') for *_, g in there.features() if g.get('handle') == own), None)


def with_titles(t, text):
    """A comment's text with each item it names followed by that item's title -
    `<#handle> (Its title)` - and each Discussion topic, `<:handle>`, and feature, `<$HANDLE>`, by
    its own, so whoever reads it knows what is meant without asking; and each image it holds at its
    full path - see IMAGE. Inside code, fenced or in backticks, all are text and stay as they are,
    as the page leaves them; so does a handle nothing has. Every mark is read in one pass, so a
    title put in is never read again for a mark of its own."""
    titles = {}

    def titled(m):
        # Keyed by mark and handle: an item and a topic may share a handle, and the mark says which.
        key = (m.group(1), m.group(2))
        if key not in titles:
            if m.group(1) == '#':
                found = stage_and_title(t, m.group(2))
                # Text written before features had a mark of their own named them <#HANDLE>.
                titles[key] = found[1] if found else feature_title(t, m.group(2))
            elif m.group(1) == ':':
                titles[key] = topic_title(t, m.group(2))
            else:
                titles[key] = feature_title(t, m.group(2))
        return f'{m.group(0)} ({titles[key]})' if titles[key] else m.group(0)
    def located(m):
        target = m.group(2).strip()
        if re.match(r'^[a-z][a-z0-9+.-]*:', target, re.I) or Path(target).is_absolute():
            return m.group(0)
        here = fetched_image(t, target)
        return f'![{m.group(1)}]({here.as_posix()})' if here else m.group(0)
    parts = re.split(r'(```.*?```|`[^`\n]*`)', text, flags=re.S)
    return ''.join(p if i % 2 else IMAGE.sub(located, MARKED.sub(titled, p)) for i, p in enumerate(parts))


#: An image in a comment, as the page pastes one: ![](images/<project>/<name>.png), a path relative
#: to the tracker's folder. Fetched, and given whole in what show prints, so whoever reads it can
#: open the file as it stands - an agent's file-reading tool shows images - instead of hunting for it.
IMAGE = re.compile(r'!\[([^\]]*)\]\(([^)\s]+)\)')


#: The sounds the page plays in a comment: Overseer's AUDIO_EXTENSION, and what else its audioBeside
#: asks of a path - relative, with no `\ : ? #` and no empty, `.` or `..` part (src/renderer.js).
SOUND = ('mp3', 'm4a', 'aac', 'ogg', 'oga', 'opus', 'webm', 'wav', 'flac')
SOUND_FILE = re.compile(r'\.(' + '|'.join(SOUND) + r')$', re.I)
#: A line of the tracker's text that may play one: what the queue looks for before it reads comments.
SOUND_HERE = re.compile(r'\.(' + '|'.join(SOUND) + r')\)', re.I)

#: The alt text that marks a sound as transcribed, the transcript quoted on the lines under it. The
#: page shows the alt only as the player's tooltip (audioPlayerHtml), so it is free to say this.
TRANSCRIBED = 'transcribed'
#: The alt text that asks for a sound to be transcribed: the box on the page's player, ticked
#: (item voice-request). A sound with any other alt text is not an instruction and holds nothing.
REQUESTED = 'transcribe'

#: Code - fenced, or in backticks - or an image or sound reference: what sounds_in walks a body by.
CODE_OR_MEDIA = re.compile(r'(```.*?```|`[^`\n]*`)|' + IMAGE.pattern, re.S)


def is_sound(path):
    return (bool(SOUND_FILE.search(path)) and not re.search(r'^/|[\\:?#]', path)
            and all(p not in ('', '.', '..') for p in path.split('/')))


def sounds_in(body):
    """Every sound a comment's text plays, as its match - alt text group 2, path group 3 - in order.
    Inside code a reference is text, as the page leaves it."""
    return [m for m in CODE_OR_MEDIA.finditer(body) if not m.group(1) and is_sound(m.group(3))]


def unheard_sounds(body):
    """The paths of the sounds in a comment's text waiting to be transcribed - those whose alt text
    is REQUESTED. A sound with no request, or already transcribed, is not one."""
    return [m.group(3) for m in sounds_in(body) if m.group(2).strip() == REQUESTED]


def fetched_image(t, target):
    """An image the tracker names, fetched into the scratch folder - or the temporary one -
    under the path the comment gives it, so it can be opened here; None if the server has none."""
    import base64
    folder = Path(os.environ.get('AGENT_SCRATCH') or tempfile.gettempdir()) / 'tracker-images' / t.project
    here = folder / Path(target.replace('\\', '/')).name
    if not here.is_file():
        try:
            got = t.server.bridge(t.name, 'load_overseer_image', {'path': t.name, 'image': target})['result']
            data = base64.b64decode(got['data'])
        except (SystemExit, KeyError, TypeError, ValueError):
            return None
        here.parent.mkdir(parents=True, exist_ok=True)
        here.write_bytes(data)
    return here.resolve()


def fetched_sound(t, target):
    """A sound the tracker names, fetched as fetched_image fetches an image - through the bridge's
    load_overseer_audio, into the scratch folder's tracker-sounds - or None if the server has none."""
    import base64
    folder = Path(os.environ.get('AGENT_SCRATCH') or tempfile.gettempdir()) / 'tracker-sounds' / t.project
    here = folder / Path(target.replace('\\', '/')).name
    if not here.is_file():
        try:
            got = t.server.bridge(t.name, 'load_overseer_audio', {'path': t.name, 'audio': target})['result']
            data = base64.b64decode(got['data'])
        except (SystemExit, KeyError, TypeError, ValueError):
            return None
        here.parent.mkdir(parents=True, exist_ok=True)
        here.write_bytes(data)
    return here.resolve()


def unheard(t):
    """Every sound on an open item not yet transcribed, as a dict each: the item's handle and title,
    the comment's `at` and author, and the sound's path - in a comment by anyone, a loop's too."""
    found = []
    for top, bottom, f in t.items():
        for c in t.nested(top, bottom, TALK):
            for path in unheard_sounds(c.get('body', '')):
                found.append({'handle': f.get('handle'), 'at': c.get('at', ''), 'author': c.get('author', ''),
                              'path': path, 'title': f.get('title', '')})
    return found


def sounds(t, args):
    """For a loop: the sounds to transcribe, as one line of JSON - with --fetch, each fetched into
    the scratch folder, its local path as `file`, or None where the server has no such file."""
    found = unheard(t)
    if args.fetch:
        for s in found:
            here = fetched_sound(t, s['path'])
            s['file'] = here.as_posix() if here else None
    print(json.dumps(found))


def instant(written):
    """A timestamp as a moment, however it is written - `+00:00` or `Z`, with or without a fraction -
    for the server writes it back in its own form; None if it is no timestamp."""
    try:
        return datetime.fromisoformat(str(written).strip().replace('Z', '+00:00'))
    except ValueError:
        return None


def node_value(node):
    """A node's value as /v1/node answers it, whatever its type: `{"Timestamp": "..."}` gives the text."""
    value = (node.get('parameters') or {}).get('value') or {}
    return next(iter(value.values()), None) if isinstance(value, dict) else None


def the_comment(t, address, at):
    """(address, body) of the comment in the list at `address` whose `at` is that moment, read from
    the server now - its address as the server names it, for a list with no key is addressed by
    position - or None if there is none."""
    answer = t.server.call('GET', '/v1/node', {'document': t.name, 'address': address}, refusable=True)
    children = (answer or {}).get('node', {}).get('children', [])
    for node, where in zip(children, (answer or {}).get('child_addresses', [])):
        if instant(named_value(node, 'at')) == at:
            return where, named_value(node, 'body') or ''
    return None


def named_value(node, name):
    """The value of the first field called `name` in a node's subtree: the template draws a
    comment's `at` and `author` in a row of their own, a div inside it."""
    for child in node.get('children', []):
        if child.get('name') == name:
            return node_value(child)
        found = named_value(child, name)
        if found is not None:
            return found
    return None


def unmentioning(text):
    """A transcript that mentions nobody: each @ outside code, and the name after it, put in
    backticks - so it is never a trailing mention, which decides who an item is for (`trailing`)."""
    parts = re.split(r'(```.*?```|`[^`\n]*`)', text, flags=re.S)
    return ''.join(p if i % 2 else re.sub(r'@[^\s`]*', lambda m: f'`{m.group(0)}`', p) for i, p in enumerate(parts))


def with_transcript(body, sound, transcript):
    """A comment's text with the sound - a match of sounds_in - marked TRANSCRIBED and the
    transcript quoted on the lines under the line it is on. Nothing else changes, but for a blank
    line after the quote where text follows it at once, which markdown would read into the quote."""
    marked = body[:sound.start()] + f'![{TRANSCRIBED}]({sound.group(3)})' + body[sound.end():]
    end = sound.end() + len(marked) - len(body)
    eol = marked.find('\n', end)
    eol = len(marked) if eol < 0 else eol
    quote = '\n'.join('> ' + line if line.strip() else '>' for line in transcript.split('\n'))
    rest = marked[eol:]
    gap = '\n' if rest.startswith('\n') and not rest.startswith('\n\n') and rest.strip() else ''
    return marked[:eol] + '\n' + quote + gap + rest


def people(t, args):
    """For a loop: everyone a comment may name, as one line of JSON - what the call that cleans up
    a voice message's transcript is told, so that it writes the names it hears as they are."""
    print(json.dumps([{'username': tag, 'name': plain(name)} for tag, name in t.server.people(t)], ensure_ascii=False))


def heard(t, args):
    """A transcript written under a sound in a comment - the one edit of an existing comment there
    is, and all it may do. Allowed on an item at any stage and with any flag: transcribing is not
    working the item. The comment is read again just before the write, so a sound the owner has
    since removed, or another loop has transcribed, is refused rather than written over; and read
    once more after it, as the list's entries are addressed by position."""
    transcript = unmentioning(text_of(args.text))
    if not transcript:
        sys.exit('a transcript with nothing in it')
    at = instant(args.at)
    if at is None:
        sys.exit(f'{args.at} is no timestamp: give the comment\'s `at`, as tracker.py sounds lists it')
    top, _, _ = t.item(args.handle)
    comments = f'{t.address_at(top)}/{TALK[0]}/{TALK[1]}'
    try:
        found = the_comment(t, comments, at)
    except Refused:
        found = None
    if not found:
        sys.exit(f'{args.handle} has no comment at {args.at} - it may have been removed')
    where, body = found
    playing = [m for m in sounds_in(body) if m.group(3) == args.path]
    if not playing:
        sys.exit(f'the comment at {args.at} on {args.handle} no longer holds {args.path}')
    waiting = [m for m in playing if m.group(2).strip() == REQUESTED]
    if not waiting:
        done = all(m.group(2).strip() == TRANSCRIBED for m in playing)
        sys.exit(f'{args.path} on {args.handle} is transcribed already' if done
                 else f'{args.path} on {args.handle} is not marked for transcription')
    t.server.set(t.name, f'{where}/body', {'String': with_transcript(body, waiting[0], transcript)})
    again = the_comment(t, comments, at)
    if not again or again[0] != where:
        sys.exit(f'the comments on {args.handle} moved while the transcript was written: the one at {where} '
                 'may not be the one meant - look at it')
    print(f'{args.handle}: transcript written under {args.path}, {len(transcript)} characters')


INBOX = 'Inbox'
# The first line of an item filed from a quick-add request, naming the request: what take reads to
# refuse a request filed already.
FROM_REQUEST = 'From the quick-add request of {added}, by {owner}:'


def requests(t):
    """The quick-add requests, as (first line, last line, fields), oldest first - none in a tracker
    whose template declares no Inbox, or that holds the whole project itself."""
    if t.header(INBOX) is None and not t.declares(INBOX):
        return []
    return sorted(t.entries(INBOX), key=lambda e: instant(e[2].get('added')) or datetime.max.replace(tzinfo=timezone.utc))


def request_at(t, added):
    """The fields of the request whose `added` is that moment, read now; it stops if there is none."""
    at = instant(added)
    if at is None:
        sys.exit(f'{added} is no timestamp: give the `added` of the request, as tracker.py inbox lists it')
    found = next((f for *_, f in requests(t) if instant(f.get('added')) == at), None)
    if found is None:
        sys.exit(f'no quick-add request of {added} - it may have been filed or taken back')
    return found


def request_address(t, f):
    """A request's address: the list is keyed by `added`, as the request writes it."""
    start = t.header(INBOX)
    root = t.root() if start is None else t.root_of(start)
    return f'{root}/{INBOX}/[{f.get("added")}]'


# How long an empty request is left before it is dropped: its writer may still be at the editor
# the request opened, and Save writes its text.
EMPTY_REQUEST_HOURS = 24


def empty_and_old(f):
    """Whether a request says nothing and has said nothing for EMPTY_REQUEST_HOURS."""
    at = instant(f.get('added'))
    return (not f.get('text', '').strip() and at is not None
            and (datetime.now(timezone.utc) - at).total_seconds() >= EMPTY_REQUEST_HOURS * 3600)


def request_claimed(f):
    """Whether a loop is filing a request: the template's hidden `working` on it, which its claim
    button sets (item quick-add-claim-race)."""
    return f.get('working') == 'true'


def request_held(f):
    """Whether a request is still its writer's to edit (item quick-add-hold). Not one that says
    nothing: that is dropped once it is old, held or not. Nor one a loop has claimed: that loop reads
    the list again as it files it, and would take a request missing from it for one that is gone."""
    return f.get('held') == 'true' and bool(f.get('text', '').strip()) and not request_claimed(f)


def waiting_requests(t, claimed_too=False):
    """The requests a loop has something to do with: those that say something, to file, and those
    empty for long enough, to drop - but for one its writer holds for editing, and one another loop
    is filing already, unless `claimed_too`."""
    return [f for *_, f in requests(t) if (f.get('text', '').strip() or empty_and_old(f))
            and not request_held(f) and (claimed_too or not request_claimed(f))]


def inbox(t, args):
    """For a loop: the quick-add requests it has something to do with, as one line of JSON, oldest
    first - each with the sounds in its text marked for transcription, and with --fetch each of
    those fetched as sounds fetches; `empty` on one to drop. With them, what the filing call is
    told and its answer checked against: the open items, as {handle, title, labels, milestones,
    parent}; the project's milestones, as {tag: {name, title, about}}, as tag --json gives its tags;
    and `taken`, every handle an item or a topic has or had. One a loop is filing already is listed
    `claimed`, for a loop to pass over; one held for editing is not listed."""
    found = []
    for f in waiting_requests(t, claimed_too=True):
        sounds_ = [{'path': path} for path in unheard_sounds(f.get('text', ''))]
        if args.fetch:
            for s in sounds_:
                here = fetched_sound(t, s['path'])
                s['file'] = here.as_posix() if here else None
        found.append({'added': f.get('added', ''), 'owner': f.get('owner', ''), 'text': f.get('text', ''),
                      'empty': not f.get('text', '').strip(), 'sounds': sounds_,
                      **({'claimed': True} if request_claimed(f) else {})})
    answer = {'requests': found}
    if any(not r['empty'] for r in found):
        answer['items'] = [{k: f.get(k, '') for k in ('handle', 'title', 'labels', 'milestones', 'parent')}
                           for *_, f in t.items()]
        answer['milestones'] = {k: {'name': n, 'title': ti, 'about': a}
                                for k, (n, ti, a) in label_texts(t, 'Milestones').items()}
        answer['taken'] = sorted(t.names())
    print(json.dumps(answer, ensure_ascii=False))


def inbox_heard(t, args):
    """A transcript written under a sound in a request's text, as heard writes one in a comment:
    the request read again first, so a sound taken out meanwhile, or transcribed, is refused."""
    transcript = unmentioning(text_of(args.text))
    if not transcript:
        sys.exit('a transcript with nothing in it')
    f = request_at(t, args.added)
    text = f.get('text', '')
    waiting = [m for m in sounds_in(text) if m.group(3) == args.path and m.group(2).strip() == REQUESTED]
    if not waiting:
        sys.exit(f'the request of {args.added} holds no {args.path} marked for transcription')
    t.server.set(t.name, f'{request_address(t, f)}/text', {'String': with_transcript(text, waiting[0], transcript)})
    print(f'request of {args.added}: transcript written under {args.path}, {len(transcript)} characters')


def filed_from(t, added):
    """The open item filed from the request of `added` already, or None."""
    at = instant(added)
    line = re.compile(re.escape(FROM_REQUEST.split('{added}')[0]) + r'(\S+),')
    for top, bottom, f in t.items():
        for c in t.nested(top, bottom, TALK)[:1]:
            m = line.match(c.get('body', ''))
            if m and instant(m.group(1)) == at:
                return f.get('handle')
    return None


def take(t, args):
    """The request of <added> filed as an item, as file files one, and taken off the list. Its owner
    is the request's, and it is not flagged auto: a person asked for it. Its first comment names the
    request, then gives its whole text - a recording and its transcript as the page shows them. A
    request filed already - by another loop, say - is taken off the list and nothing is filed. Prints
    {"handle", "filed"} as JSON."""
    f = request_at(t, args.added)
    text = f.get('text', '').strip()
    if not text:
        sys.exit(f'the request of {args.added} says nothing: an empty one is dropped, not filed')
    t.reload()
    there = filed_from(t, args.added)
    if there is None:
        owner = f.get('owner') or None
        note_ = FROM_REQUEST.format(added=f.get('added'), owner=owner or 'someone not signed in') + '\n\n' + text
        given = argparse.Namespace(handle=args.handle, title=args.title, labels=args.labels,
                                   milestones=args.milestones, parent=args.parent,
                                   after=args.after, points=1, ask=None, review=False, note=None,
                                   for_=getattr(args, 'for_', None))
        # The note is given whole, past text_of: a request's text may begin with an @.
        with contextlib.redirect_stdout(io.StringIO()):
            file_in(t, given, owner=owner, auto=False)
        add_comment(t, args.handle, note_, literal=True)
    # Keyed by `added`, so the address cannot have gone stale.
    t.server.call('POST', '/v1/remove', {'document': t.name, 'address': request_address(t, f)})
    print(json.dumps({'handle': there or args.handle, 'filed': there is None}))


def inbox_drop(t, args):
    """An empty request taken off the list: one whose writer cancelled the editor it opened."""
    f = request_at(t, args.added)
    if f.get('text', '').strip():
        sys.exit(f'the request of {args.added} says something: it is filed, not dropped')
    t.server.call('POST', '/v1/remove', {'document': t.name, 'address': request_address(t, f)})
    print(f'request of {args.added} dropped')


def inbox_claim(t, args):
    """For a loop: the request of <added> marked as the one it is filing, as one line of JSON -
    claimed, or refused with the template's words when another loop has it already, or its writer
    holds it for editing. It is the template's claim button on the request pressed, which refuses
    one claimed already in the same write that claims it: of two loops pressing at once, sharing a
    key or not, one is refused. A template with no such button yet is answered `unclaimable`, and claimed: the loop files it as it
    did before there was one, with take's check of an item filed from it already as its guard."""
    f = request_at(t, args.added)
    if request_claimed(f):
        print(json.dumps({'added': args.added, 'claimed': False, 'refused': TAKEN}))
        return
    try:
        t.server.event(t.name, f'{request_address(t, f)}/claim', 'click')
    except Refused as refused:
        why = next((words for words in (TAKEN, HELD_FOR_EDITING) if words in str(refused)), None)
        if why:
            print(json.dumps({'added': args.added, 'claimed': False, 'refused': why}))
        else:
            print(json.dumps({'added': args.added, 'claimed': True, 'unclaimable': True}))
        return
    except SystemExit as e:
        # The server answers 404 for a button the template does not declare - and for a request
        # taken off the list since it was read, which request_at says so of when read again.
        if ': 404 ' not in str(e):
            raise
        t.reload()
        request_at(t, args.added)
        print(json.dumps({'added': args.added, 'claimed': True, 'unclaimable': True}))
        return
    print(json.dumps({'added': args.added, 'claimed': True}))


def inbox_release(t, args):
    """For a loop: a request it claimed let go of again, for another loop - or its own next run -
    to file. Quiet when there is nothing to let go of: the request is gone, filed or taken back
    meanwhile, or it is not claimed - so a release never stops a loop that is ending."""
    at = instant(args.added)
    f = next((f for *_, f in requests(t) if at is not None and instant(f.get('added')) == at), None)
    if f is None or not request_claimed(f):
        print(f'request of {args.added}: nothing to release')
        return
    address = request_address(t, f)
    t.server.set(t.name, f'{address}/working', {'Boolean': False})
    # The account the press recorded: the row shows none once nobody is filing it.
    try:
        t.server.set(t.name, f'{address}/worker_by', {'String': ''})
    except SystemExit as e:
        print(f'request of {args.added}: released, but its worker_by could not be cleared: {e}', file=sys.stderr)
    print(f'request of {args.added}: released')


# What the template's hidden button on a rule says when the rule is not to be spawned now: another
# loop has just spawned it, its schedule was changed, or this machine's clock is ahead.
NOT_DUE = 'not due yet'


def needed(rule):
    """Whether a rule is marked as needed: the template's `wanted`, which a spawn leaves as false."""
    return rule.get('wanted') == 'true'


def rules_due(t):
    """The handles of the rules to spawn now, by what the tracker's text says of them. By its
    schedule, whatever is being worked: one with no `every` written, or 0, has none, and one with no
    `next_at` that can be read is due, as the template's default is long past. Or as needed, once no
    item is being worked: a halted one does not count, as no session runs on it and it can stay so
    for days. The template's button has the last word."""
    moment = datetime.now(timezone.utc)
    idle = not any(claimed(f) and not f.get('halted') for *_, f in t.items())
    due = []
    for *_, f in t.rules():
        try:
            every = int(f.get('every') or 0)
        except ValueError:
            every = 0
        at = instant(f.get('next_at'))
        if at is not None and at.tzinfo is None:
            at = at.replace(tzinfo=timezone.utc)
        scheduled = every > 0 and (at is None or at <= moment)
        if f.get('handle') and (scheduled or idle and needed(f)):
            due.append(f['handle'])
    return due


def spawn(t, args):
    """For a loop: a rule that is due or needed spawned into the open items, as one line of JSON - spawned, with
    the new item's handle, or refused, with the template's words. It is the template's hidden button
    on the rule pressed, which checks that the rule is to be spawned, copies it, sets its next time
    and clears its mark in one write: of two loops pressing at once, one is refused. The new item's handle is the template's to
    choose, so it is found by reading the items again, and left out where it cannot be told from
    another filed at that moment."""
    found = next(((top, f) for top, _, f in t.rules() if f.get('handle') == args.rule), None)
    if found is None:
        sys.exit(f'no rule {args.rule} in {t.project}')
    top, rule = found
    before = {f.get('handle') for *_, f in t.items()}
    try:
        t.server.event(t.name, f'{t.address_at(top)}/spawn_due', 'click')
    except Refused as refused:
        said = NOT_DUE if NOT_DUE in str(refused) else str(refused) or 'refused with no reason given'
        print(json.dumps({'rule': args.rule, 'spawned': False, 'refused': said}, ensure_ascii=False))
        return
    t.reload()
    new = [f for *_, f in t.items() if f.get('handle') not in before and f.get('title', '') == rule.get('title', '')]
    print(json.dumps({'rule': args.rule, 'spawned': True} | ({'handle': new[0]['handle']} if len(new) == 1 else {})))


def rule_entry(t, handle):
    """A rule by its handle, as (first line, last line, fields)."""
    found = next((e for e in t.rules() if e[2].get('handle') == handle), None)
    if found is None:
        known = ', '.join(f.get('handle', '') for *_, f in t.rules())
        sys.exit(f'no rule {handle} in {t.project}; ' + (f'the rules are {known}' if known else 'it has none'))
    return found


def rule_schedule(f):
    """When a rule is spawned, in words."""
    every = f.get('every') or '0'
    timed = f'every {every} {f.get("unit") or "days"}, next {(f.get("next_at") or "at once")[:10]}' if every != '0' else 'no schedule'
    return timed + (', needed: to be spawned once no item is being worked' if needed(f) else '')


def rule(t, args):
    """The project's rules, a line each, or one in full: what its items are made with, and its
    conversation - the first comment what is to be done every time, the rest for its next item."""
    if not args.rule:
        rows = [f for *_, f in t.rules()]
        width = max((len(f.get('handle', '')) for f in rows), default=0)
        for f in rows:
            print(f'{f.get("handle", ""):{width}}  {f.get("title", "")} ({rule_schedule(f)})')
        if not rows:
            print(f'{t.project} has no rules')
        return
    top, bottom, f = rule_entry(t, args.rule)
    for name in ORDER:
        if f.get(name):
            print(f'{name:10} {f[name]}')
    print(f'spawned    {rule_schedule(f)}')
    said = t.nested(top, bottom, TALK)
    print(f'\nconversation, oldest first: {len(said) or "nothing said yet"}')
    for c in said:
        print(f'\n--- {c.get("at", "")[:16].replace("T", " ")}  {c.get("author", "")}\n{with_titles(t, c.get("body", ""))}')


def require(t, args):
    """A rule marked as needed, with a comment saying why: a loop spawns it once no item is being
    worked, one item however many asked, and the comment goes to that item. The mark is written
    first, so that a template without it refuses before anything is said. In a session no loop can
    spawn the rule between the two writes, as the session's own item is still being worked."""
    top, bottom, f = rule_entry(t, args.rule)
    why = text_of(args.note)
    if not why:
        sys.exit('say in the --note why the rule is needed: the session that does the work reads it')
    if not t.nested(top, bottom, TALK):
        sys.exit(f'the rule {args.rule} has no comment yet, and its first is what it says to do every time: '
                 'the note would be taken for that. Its instructions are to be written first')
    already = needed(f)
    if not already:
        try:
            t.server.set(t.name, f'{t.address_at(top)}/wanted', typed('wanted', 'true'))
        except SystemExit as e:
            sys.exit(f'{args.rule} could not be marked as needed, and nothing was written: {e}\nA project '
                     "template from before rules could be marked has no such field: the server's Overseer then needs updating")
        t.reload()
        top, bottom, _ = rule_entry(t, args.rule)
    item = os.environ.get('OVERSEER_ITEM')
    if item:
        # The item is of the tracker the loop is on, which --doc may not name.
        home = Path(DEFAULT).stem if DEFAULT else t.project
        why = (f'<#{item}>' if home == t.project else f'{home}:{item}') + f': {why}'
    said = add_comment(t, args.rule, why, literal=True, entry=(top, bottom))
    print(f'{args.rule}: {"was marked as needed already" if already else "marked as needed"}; {said}. '
          'A loop files one item from it once no item is being worked')


def find_any(t, handle):
    """What a handle names, with its kind first: an item wherever it is - ('item', where, first
    line, last line, fields, closed), `where` the text its lines are in, the tracker's own or a part
    of its History's; reading a closed one is every agent's to do, changing one a person's - or a
    topic of the Discussion tab, or a feature, both in the tracker's own text: ('topic', t, first
    line, last line, fields, False). An item first, then a topic - their handles are one pool, so
    one is never both - then a feature, whose handle is in capitals and matched as written."""
    hits = [e for e in t.items() if e[2].get('handle') == handle]
    if hits:
        return ('item', t, *hits[0], False)
    hits = [e for e in t.closed() if e[3].get('handle') == handle]
    if hits:
        return ('item', *hits[0], True)
    for kind, entries in (('topic', t.topics), ('feature', t.features)):
        hits = [e for e in entries() if e[2].get('handle') == handle]
        if hits:
            return (kind, t, *hits[0], False)
    if any(f.get('handle') == handle for *_, f in t.rules()):
        sys.exit(f'{handle} is a rule: tracker.py rule {handle} shows it')
    sys.exit(f'no item, topic or feature {handle}'
             + (" - a feature's handle is in capitals" if handle.upper() in {f.get('handle') for *_, f in t.features()} else ''))


def show(t, args):
    # Another project's item, read in its own tracker: what is around it is around it there.
    t, handle = t.resolve(args.handle)
    kind, where, top, bottom, f, closed = find_any(t, handle)
    said = where.nested(top, bottom, TALK)
    if kind != 'item':
        show_entry(t, args, kind, f, said)
        return
    rows, more = related(t, f, handle)
    lines = show_lines(t, args, f, closed, said, rows, more)
    if args.json:
        # The text as well, as `show` prints it: the loop puts it in a prompt, and reads the
        # fields too, in one call rather than two (trackerstart).
        print(json.dumps(dict(f, kind='item', closed=closed, waiting=[] if closed else waiting_on(t, f),
                              related=[dict(zip(('relation', 'handle', 'stage', 'title'), r)) for r in rows],
                              comments=said, work=where.nested(top, bottom, WORK), text='\n'.join(lines))))
        return
    print('\n'.join(lines))


def show_lines(t, args, f, closed, said, rows, more):
    """The item as `show` prints it, line by line."""
    out = []
    # A closed item's rating is a person's, and written only where it is not the template's own.
    for name in (['finished_at', 'status', 'rating'] if closed else []) + ORDER:
        if name in f and f[name] != '':
            out.append(f'{name:10} {f[name]}')
    if t.project != Path(args.doc).stem:
        out.append(f'project    {t.project} - another project\'s item: read it here, change nothing in it')
    if closed:
        out.append('closed     - it can be read, and only a person changes it')
    else:
        held_by = waiting_on(t, f)
        parts = [h for h in held_by if h not in split(f.get('after'))]
        named = [', '.join(h for h in held_by if h not in parts)] + ([f'its parts {", ".join(parts)}'] if parts else [])
        out.append(f'waiting    {"on " + "; ".join(x for x in named if x) if held_by else "no"}')
    if rows:
        width = max(len(r[1]) for r in rows)
        out.append('\nrelated - tracker.py show <handle> for any of them:')
        for rel, h, stage, title in rows:
            out.append(f'  {rel:9} {h:{width}}  {stage:10} {title}')
        for line in more:
            out.append(f'  {line}')
    out.append(f'\nconversation, oldest first: {len(said) or "nothing said yet"}')
    for c in said:
        out.append(f'\n--- {c.get("at", "")[:16].replace("T", " ")}  {c.get("author", "")}\n{with_titles(t, c.get("body", ""))}')
    return out


def feature_related(t, f):
    """The features around one, as (relation, handle, standing, title): those it needs, excludes and
    goes with, then those that name it so - needed by, excluded by, goes with - where it does not
    name them back. A handle no feature has is shown as it is written, with a ? for its standing."""
    others = {g.get('handle'): g for *_, g in t.features() if g.get('handle')}
    row = lambda rel, h: (rel, h, others[h]['standing'] if h in others else '?', others.get(h, {}).get('title', ''))
    rows = [row(word, h) for r, word in FEATURE_RELATIONS.items() for h in split(f.get(r))]
    back = {'requires': 'needed by', 'incompatible': 'excluded by', 'synergies': 'goes with'}
    for r, word in back.items():
        mine = split(f.get(r))
        rows += [row(word, h) for h, g in others.items() if f.get('handle') in split(g.get(r)) and h not in mine]
    return rows


def show_entry(t, args, kind, f, said):
    """A topic or a feature, as `show` prints it: its fields, what it is and how text names it, a
    feature's texts and the features around it, and its conversation - with --json, all of that as
    fields, and the text as well."""
    mark = ':' if kind == 'topic' else '$'
    names = (['added', 'handle', 'owner', 'title', 'pinned', 'touched_at'] if kind == 'topic'
             else FEATURE_ORDER)
    out = [f'{name:10} {f[name]}' for name in names if f.get(name) not in (None, '', 'false')]
    what = 'a Discussion topic' if kind == 'topic' else 'a feature of the Features tab'
    out.append(f'kind       {kind} - {what}, named <{mark}{f.get("handle")}> in text: read it and comment on it, '
               'never work it')
    if t.project != Path(args.doc).stem:
        out.append(f'project    {t.project} - another project\'s {kind}: read it here, change nothing in it')
    rows = feature_related(t, f) if kind == 'feature' else []
    if kind == 'feature':
        for name in FEATURE_DETAIL:
            out.append(f'\n## {name}\n\n{with_titles(t, f[name]) if f.get(name) else "(nothing written)"}')
    if rows:
        width = max(len(r[1]) for r in rows)
        out.append('\nrelated - tracker.py show <HANDLE> for any of them:')
        for rel, h, standing, title in rows:
            out.append(f'  {rel:11} {h:{width}}  {standing:10} {title}')
    out.append(f'\nconversation, oldest first: {len(said) or "nothing said yet"}')
    for c in said:
        out.append(f'\n--- {c.get("at", "")[:16].replace("T", " ")}  {c.get("author", "")}\n{with_titles(t, c.get("body", ""))}')
    if args.json:
        extra = {'related': [dict(zip(('relation', 'handle', 'standing', 'title'), r)) for r in rows]} if kind == 'feature' else {}
        print(json.dumps(dict(f, kind=kind, closed=False, comments=said, **extra, text='\n'.join(out))))
        return
    print('\n'.join(out))


def about(t, args):
    """What the project is, as its tracker describes it to everyone who opens it - the loop puts it
    in every session's system prompt, between AUTOTASK.md and the brief."""
    if t.base():
        # Inheriting the project template, the tracker sets the root's field: `- description = "..."`
        # one level in from the root. Not set, it says nothing - not the template's placeholder.
        # A `text description` further down is some other template's, as a feature list's is.
        root = t.lines[t.root_line()]
        line = next((l for l in t.lines if l.startswith(indent_of(root) + '    - description = ')), None)
    else:
        line = next((l for l in t.lines if l.lstrip().startswith('text description (')), None)
    m = line and re.search(r'= "(.*)"\s*$', line)
    if m:
        print(unescape(m.group(1)).strip())


def tag_texts(t):
    """Each tag with its name and what the project says about it - its `About` text, empty if
    nothing is said."""
    return {k: (name, about) for k, (name, _, about) in label_texts(t, 'Labels').items()}


def label_texts(t, name):
    """Each entry of a label list - Labels, or Milestones - as tag: (name, title, about): its name,
    the line shown when a pointer rests on its chip, and its `About` text, empty where nothing is
    said. Empty for a tracker whose template declares no such list, as an older one has no
    Milestones."""
    if t.header(name) is None and not t.declares(name):
        return {}
    out = {}
    for top, bottom, f in t.entries(name):
        block = t.block(top, bottom, 'div About')
        text = ''
        if block and block[0] != block[1]:
            own = indent_of(t.lines[block[0]]) + '    '
            for line in t.lines[block[0] + 1:block[1]]:
                m = FIELD.match(line)
                if m and m.group(1) == own and m.group(2) == 'about':
                    text = value_of(m.group(3))
        out[f.get('tag')] = (f.get('name') or f.get('tag'), (f.get('title') or '').strip(), text.strip())
    return out


def tag(t, args):
    if args.json:
        print(json.dumps({k: {'name': n, 'title': ti, 'about': a} for k, (n, ti, a) in label_texts(t, 'Labels').items()}))
        return
    texts = tag_texts(t)
    if not args.tag:
        for k, (name, text) in texts.items():
            print(f'{k:14} {name:20} {"says something - tracker.py tag " + k if text else ""}')
        return
    if args.tag not in texts:
        sys.exit(f'no tag {args.tag}; the tags are {", ".join(texts)}')
    name, text = texts[args.tag]
    print(f'{args.tag} - {name}\n\n{text or "(nothing is written about it)"}')


def move(t, args):
    _, _, f = t.item(args.handle)
    if args.stage == 'asked':
        sys.exit('asked is a flag, not a stage: tracker.py ask <handle> <question> adds the question to the '
                 'note, moves the item to planning and flags it asked')
    if args.stage == 'discuss':
        sys.exit('discuss is a flag a person sets; the stage is planning')
    if args.stage not in t.stages():
        sys.exit(f'no stage {args.stage}; the stages are {", ".join(t.stages())}')
    if args.stage in CLOSING:
        sys.exit(f'{args.stage} is for a person to pick - move it to testing, or ask')
    leave_alone(f, args.handle)
    # The template withholds parts from an item without open parts: with none, nothing would ever
    # move it on to testing.
    if args.stage == PARTS and not open_parts(t, args.handle):
        sys.exit(f'{args.handle} has no open parts - {PARTS} is for an item that waits only on them; '
                 f'file its parts with --parent {args.handle} first')
    if args.stage == 'ready' and flagged(f, 'discuss'):
        sys.exit(f'{args.handle} is flagged discuss: only your thoughts are wanted - give them with '
                 f'tracker.py ask, which moves it to planning and flags it asked')
    if args.complexity is not None and args.complexity not in t.complexities():
        sys.exit(f'no complexity {args.complexity}; the scale is {", ".join(t.complexities())}')
    # A complexity already set - by the person who filed the item, or by an earlier plan - stays: the
    # tracker does not say who set it, and the owner asked that a triage never override theirs. The
    # same value again goes through, so a move that passes it by habit is not refused.
    if (args.complexity is not None and f['complexity'] != UNASSIGNED
            and args.complexity != f['complexity']):
        sys.exit(f'{args.handle} has its complexity, {f["complexity"]}, set already, and it stays - '
                 f'move it without --complexity, and say in the note if you think it is wrong')
    complexity = args.complexity or f['complexity']
    # Whoever moves an item to ready has just made its plan, so they are the one to judge how hard
    # it is to build; on an unattended run nobody else will.
    if args.stage == 'ready' and complexity == UNASSIGNED:
        sys.exit(f'{args.handle} goes to ready with its complexity - add --complexity '
                 f'{"|".join(c for c in t.complexities() if c != UNASSIGNED)}')
    # Points filed with an item are a guess made before anyone looked at the code; whoever plans it
    # knows better, and says so with the move. They are what it is worth in the task history once
    # finished, so a change is printed, for the note to say why.
    was = str(f.get('points', '1'))
    if args.points is not None and args.points < 1:
        sys.exit('points are 1 or more: 1 the smallest thing worth writing down, 8 most of a day')
    if getattr(args, 'review', False):
        review_allowed(t, args, args.handle)
    # The comment goes with the move, saying what the move did: once at testing, the item is a
    # person's, and a comment after it reads as something said to them, not as the move's own.
    said = add_comment(t, args.handle, args.note) if args.note else None
    t.set_field(args.handle, 'stage', None if args.stage == 'filed' else quoted(args.stage))
    if args.complexity is not None:
        t.set_field(args.handle, 'complexity', None if complexity == UNASSIGNED else quoted(complexity))
    if args.points is not None:
        t.set_field(args.handle, 'points', str(args.points))
    flags = split(f['flags'])
    # Set after the stage, in the same command: the loop reads the item's flags only once the
    # session ends, so an item moved to testing here is never finished in between.
    reviewed = getattr(args, 'review', False) and REVIEW not in flags
    if reviewed:
        t.set_field(args.handle, 'flags', quoted(', '.join(flags + [REVIEW])))
    changed = f' ({f["complexity"]} -> {complexity})' if complexity != f['complexity'] else ''
    if args.points is not None and str(args.points) != was:
        changed += f' (points {was} -> {args.points})'
    if reviewed:
        changed += f', flagged {REVIEW}'
    print(f'{args.handle}: {f["stage"]} -> {args.stage}{changed}' + (f'; {said}' if said else ''))


def review_allowed(t, args, handle):
    """Refuse the review flag where an agent may not set it: on a template from before review, which
    has no such flag, and without a note - the flag holds the item at testing for a person, and the
    note is where they read what to check or decide (item agent-review)."""
    if REVIEW not in t.flag_words():
        sys.exit(f'{t.project}\'s template has no {REVIEW} flag yet: every item at testing there waits for a '
                 f'person already, unless flagged {TRUSTED}')
    if not (args.note and text_of(args.note)):
        sys.exit(f'--review with no --note: say there what a person is to check or decide on {handle} before '
                 f'it closes')


def text_of(given):
    """The text given, or with @ in front of a path, what that file holds. Text written to a file
    with an editor never passes through a shell, which in Bash would run anything in backticks or
    $( ) inside double quotes - and a comment quoting a formula holds both. A comment is markdown,
    so the file's lines are kept."""
    if given.startswith('@'):
        path = Path(given[1:])
        if not path.is_file():
            sys.exit(f'no file {path} - write the text there first, or give it without the @')
        given = path.read_text(encoding='utf-8').replace('\r\n', '\n')
    return given.strip()


def author():
    return os.environ.get('AGENT_AUTHOR') or 'agent'


def add_comment(t, handle, text, literal=False, entry=None):
    """Add a comment at the end of an open item's conversation, dated now and signed by whoever
    AGENT_AUTHOR names - `literal` when the text is already read, so an @ at its start is text - or
    of the topic or feature whose lines `entry` gives. Says what it added."""
    body = text.strip() if literal else text_of(text)
    if not body:
        sys.exit('a comment with nothing in it')
    top, bottom = entry or t.item(handle)[:2]
    values, signed = comment(t, body)
    t.add_nested(top, bottom, TALK, values)
    return f'comment added, signed {signed}, {len(body)} characters'


def comment(t, body):
    """A comment's fields, dated now, and who it is signed by: the account the key acts as - drawn
    as its chip - with what AGENT_AUTHOR names, the model, as its status beside it."""
    values = {'at': quoted(now()), 'author': quoted(author()), 'body': quoted(body)}
    model = os.environ.get('AGENT_AUTHOR', '')
    values['author'] = quoted(t.server.me())
    values['status'] = quoted(model)
    return values, t.server.me() + (f' ({model})' if model else '')


def note(t, args):
    """A comment on any open item, whatever its stage or flags: it changes neither, so an item
    waiting on a person or on its parts takes one as well - something its reader should know. A
    closed one does not: t.item refuses History. A topic of the Discussion tab or a feature takes one
    too, in its own conversation - this project's, as an item's is."""
    if ':' not in args.handle and not any(f.get('handle') == args.handle for _, _, f in t.items()):
        kind, _, top, bottom, _, closed = find_any(t, args.handle)
        if kind != 'item':
            print(f'{args.handle}: {add_comment(t, args.handle, args.text, entry=(top, bottom))}')
            return
    t.item(args.handle)
    said = add_comment(t, args.handle, args.text)
    print(f'{args.handle}: {said}')


def ask(t, args):
    """A question for a person, in one step: a comment asks it, the item goes to planning - its
    plan is not finished while the question is open - and the asked flag holds it until they
    answer and take the flag off. Never a flag without its question."""
    _, _, f = t.item(args.handle)
    leave_alone(f, args.handle)
    ask_on(t, args, f)


def ask_unpushed(t, args):
    """The loop's own question about an item's commits, which it could not push (item
    triage-before-dirty-tree-repair): asked at testing too, where a build is by the time its push
    fails. The item comes back to planning, held, or it would be finished without its work.
    Anything else that waits on a person, or on its parts, is refused as ever."""
    _, _, f = t.item(args.handle)
    if f['stage'] != 'testing' or held(f):
        leave_alone(f, args.handle)
    ask_on(t, args, f)


def ask_on(t, args, f):
    """The question, the stage and the flag, on an item found free to be asked on."""
    said = add_comment(t, args.handle, args.question)
    if f['stage'] != 'planning':
        t.set_field(args.handle, 'stage', quoted('planning'))
    flags = split(f['flags'])
    t.set_field(args.handle, 'flags', quoted(', '.join(flags + ['asked'])))
    print(f'{args.handle}: {f["stage"]} -> planning, flagged asked; {said}')


# The controls a reader clicks in a comment's preview (overseer:text-ed-ex), read as Overseer's
# renderer reads them: at the start of a list line, after any quote marks and its bullet, a box
# `[ ]` / `[x]` or a selector's option `( )` / `(x)`. A click in a tracker signs the line it
# decides with the clicker's chip at its end, `- (x) B <@ap31>`; a vote, `(+n)`, decides nothing.
CONTROL_LEAD = r'^((?:[ \t]*>)*([ \t]*)(?:[-*+]|\d{1,9}[.)])[ \t]+)'
BOX_LINE = re.compile(CONTROL_LEAD + r'\[([ xX])\](?=[ \t]|$)')
CHOICE_LINE = re.compile(CONTROL_LEAD + r'\(([ xX])\)(?=[ \t]|$)')
SIGNERS = re.compile(r'(?:[ \t]+<@[^<>&\s]+>)+[ \t]*$')
FENCE = re.compile(r'^(?:[ \t]*>)*[ \t]*(```|~~~)')


def controls(body):
    """A comment's clickable controls: (selectors, boxes), each selector the list of its options,
    and each option and each box as (decided, its words, the people who signed it). A selector is
    the run of options at one indent that no other text at that indent or less breaks; a code
    fence's lines are code, not controls."""
    selectors, boxes, open_ = [], [], {}
    fenced = False
    for line in body.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced or not line.strip():
            continue
        signed = SIGNERS.search(line)
        words = line[:signed.start()] if signed else line
        signers = re.findall(r'<@([^<>&\s]+)>', signed.group(0)) if signed else []
        if m := BOX_LINE.match(words):
            boxes.append((m.group(3) != ' ', words[m.end():].strip(), signers))
            indent = len(m.group(2))
        elif m := CHOICE_LINE.match(words):
            indent = len(m.group(2))
            for deeper in [i for i in open_ if i > indent]:
                del open_[deeper]
            if indent not in open_:
                open_[indent] = []
                selectors.append(open_[indent])
            open_[indent].append((m.group(3) != ' ', words[m.end():].strip(), signers))
            continue
        else:
            indent = len(line) - len(line.lstrip(' \t>'))
        for ended in [i for i in open_ if i >= indent]:
            del open_[ended]
    return selectors, boxes


def click_answer(comment):
    """What a person answered by clicking in a comment of a loop's: each choice made and box ticked
    as (its words, who signed it), once every selector in it has exactly one option chosen and
    every box is ticked, each signed by someone other than the comment's author. None while
    anything is left undecided, a line is signed only by its author or by no one - ticked as the
    comment was written - or the comment has no controls."""
    selectors, boxes = controls(comment.get('body', ''))
    if not selectors and not boxes:
        return None
    others = lambda signers: [s for s in signers if s != comment.get('author')]
    decided = []
    for options in selectors:
        chosen = [o for o in options if o[0]]
        if len(chosen) != 1:
            return None
        decided.append(chosen[0])
    if not all(box[0] for box in boxes):
        return None
    decided += boxes
    if not all(others(signers) for _, _, signers in decided):
        return None
    return [(words, others(signers)) for _, words, signers in decided]


def answered_by_click(t):
    """The open items flagged asked whose question has been answered by a click (item
    md-controls-agents), as (handle, answer): the last comment on the item is a loop's session's,
    and click_answer finds it decided. A person's comment after the question is an answer they
    take the flag off for themselves, as before, and an older comment's controls - a testing
    checklist, say - never answer a question asked since."""
    found = []
    for top, bottom, f in t.items():
        if not flagged(f, 'asked') or f['stage'] in CLOSING:
            continue
        said = t.nested(top, bottom, TALK)
        if said and by_bot(said[-1]) and (answer := click_answer(said[-1])):
            found.append((f['handle'], answer))
    return found


#: How much of a choice's words the comment saying it was answered repeats.
ANSWER_SHOWN = 120


def answered(t, args):
    """For a loop: take the asked flag off each item - of those named, or every one when none is -
    whose question has been answered by a click, and say so in a comment that repeats the
    choices. The comment is signed as a loop's (`by_bot`), so the chips it repeats never make the
    item any account's (`bots`). Prints {"lifted": [handles]} as one line of JSON."""
    lifted = []
    for handle, answer in answered_by_click(t):
        if args.handles and handle not in args.handles:
            continue
        _, _, f = t.item(handle)
        t.set_field(handle, 'flags', quoted(', '.join(x for x in split(f['flags']) if x != 'asked')))
        shown = lambda words: words if len(words) <= ANSWER_SHOWN else words[:ANSWER_SHOWN].rstrip() + '...'
        lines = [f'- {shown(words)} - {", ".join(f"<@{who}>" for who in people)}' for words, people in answer]
        body = ('Answered by a click in the question above, so the loop has taken the `asked` flag off:\n\n'
                + '\n'.join(lines))
        top, bottom, _ = t.item(handle)
        values, _ = comment(t, body)
        if not value_of(values['status']):
            values['status'] = quoted('agentloop')
        t.add_nested(top, bottom, TALK, values)
        lifted.append(handle)
    print(json.dumps({'lifted': lifted}))


def after(t, args):
    _, _, f = t.item(args.handle)
    leave_alone(f, args.handle)
    waits = split(f.get('after'))
    for h in args.handles:
        h = own_name(t, h)
        if h == args.handle:
            sys.exit('an item cannot wait on itself')
        if not t.knows(h):
            sys.exit(f'no item {h}, open or finished')
        refuse_family(t, args.handle, h)
        if h not in waits:
            waits.append(h)
    t.set_field(args.handle, 'after', quoted(', '.join(waits)))
    print(f'{args.handle}: after {", ".join(waits)}')


def refuse_family(t, handle, h):
    """Refuse an after that names the item's own part, which it waits on already, or its parent or
    one above, which waits on it in turn: neither could ever be taken."""
    if h in open_parts(t, handle):
        sys.exit(f'{h} is a part of {handle}, which waits on its open parts already - no after is needed')
    if h in ancestors(t, handle):
        sys.exit(f'{h} is above {handle} in its parts, and waits on it - '
                 f'{handle} waiting on {h} would leave neither ever free')


def own_name(t, handle):
    """A handle as this tracker writes it: this project's own items without the project's name."""
    return handle.split(':', 1)[1] if handle.startswith(f'{t.project}:') else handle


def file(t, args):
    """A new item: at filed, or with --ask at planning, flagged asked, its question its first
    comment - one that needs a person before anyone can work it, which would otherwise be handed to
    the next session the moment it is filed. With --into, in another project's tracker, for work
    that belongs there: it says where it came from. Either way it is the
    person's whose item the session works, OVERSEER_ITEM, if that item has an owner."""
    owner = owner_of(t, os.environ.get('OVERSEER_ITEM'))
    if args.into and args.into != t.project:
        there = t.other(args.into)
        # Read again: another loop may have written it since.
        target = Tracker(there.name, t.server)
        file_in(target, args, origin=os.environ.get('OVERSEER_ITEM'), into=True, owner=owner)
        return
    file_in(t, args, owner=owner)


def owner_of(t, handle):
    """The owner of an item - this project's, or project:handle - open or closed, as History keeps
    it too; None when it has none, or there is no such item."""
    if not handle:
        return None
    there, own = t.peek(handle)
    if there is None:
        return None
    for f in [f for _, _, f in there.entries('Items')] + [f for *_, f in there.closed()]:
        if f.get('handle') == own:
            return f.get('owner') or None
    return None


def file_in(t, args, origin=None, into=False, owner=None, auto=None):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', args.handle):
        sys.exit('a handle is short, lower case: letters, digits, - and _')
    if args.handle in t.names():
        sys.exit(f'{args.handle} is taken in {t.project}')
    labels = split(args.labels)
    unknown = [l for l in labels if l not in t.labels()]
    if unknown:
        sys.exit(f'no such tag {", ".join(unknown)} in {t.project}; its tags are {", ".join(t.labels())}')
    milestones = split(getattr(args, 'milestones', None))
    known = list(label_texts(t, 'Milestones'))
    unknown = [m for m in milestones if m not in known]
    if unknown:
        sys.exit(f'no such milestone {", ".join(unknown)} in {t.project}; '
                 + (f'its milestones are {", ".join(known)}' if known else 'it has none'))
    after_ = [own_name(t, h) for h in split(args.after)]
    for h in after_ + ([args.parent] if args.parent else []):
        if not t.knows(h):
            sys.exit(f'no item {h} for {t.project}, open or finished')
    if args.parent and ':' in args.parent:
        sys.exit('a parent is an item of the same project')
    if args.parent:
        above = [args.parent] + ancestors(t, args.parent)
        if any(h in above for h in after_):
            sys.exit(f'a part cannot come after {args.parent} or an item above it: those wait on their open '
                     f'parts, so neither would ever be free')
    question = text_of(args.ask) if args.ask is not None else None
    if args.ask is not None and not question:
        sys.exit('--ask with no question: never a flag without its question')
    # Filed with its level, an item is ready: whoever splits an item has planned its parts, and a
    # triage of each would only read the plan again (item split-parts).
    complexity = getattr(args, 'complexity', None)
    if complexity is not None:
        levels = [c for c in t.complexities() if c != UNASSIGNED]
        if complexity not in levels:
            sys.exit(f'no complexity {complexity} to file an item with; the scale is {", ".join(levels)} - '
                     f'without --complexity it is filed to be planned')
        if into:
            sys.exit('--complexity files an item ready to build, and another project\'s is planned there: '
                     'file it without')
        if question:
            sys.exit('--complexity files an item ready to build, and --ask one that waits for an answer: '
                     'give one of them')
        if not args.note or not text_of(args.note):
            sys.exit('--complexity with no --note: the note is the plan the item is built from')
    if getattr(args, 'review', False):
        review_allowed(t, args, args.handle)
    # The `for` column: an account the server keeps, as the page's picker offers them, so a slip
    # in the name never files an item no loop will ever take. Whether the tracker is shared with
    # it cannot be told: the server shows sharing only to the document's owner, not to a bot's key.
    assignee = getattr(args, 'for_', None)
    if assignee:
        known = [tag for tag, _ in t.server.people(t)]
        if assignee not in known:
            sys.exit(f'no account {assignee} on the server of {t.project}; its accounts are {", ".join(known)}')
    fields = {'added': quoted(now()), 'handle': quoted(args.handle)}
    if owner:
        fields['owner'] = quoted(owner)
    if assignee:
        fields['assignee'] = quoted(assignee)
    fields['title'] = quoted(args.title)
    if question:
        fields['stage'] = quoted('planning')
    if args.parent:
        fields['parent'] = quoted(args.parent)
    if after_:
        fields['after'] = quoted(', '.join(after_))
    if labels:
        fields['labels'] = quoted(', '.join(labels))
    if milestones:
        fields['milestones'] = quoted(', '.join(milestones))
    # Filed by an agent of its own accord: the loop says so in the environment it runs sessions
    # in, so the flag is right whether or not the agent remembers it.
    # A quick-add request is a person's, not an agent's own accord: take says so (auto=False).
    if auto is None:
        auto = bool(os.environ.get('AGENTIC_LOOP'))
    flags = (['auto'] if auto else []) + (['asked'] if question else []) + ([REVIEW] if getattr(args, 'review', False) else [])
    if flags:
        fields['flags'] = quoted(', '.join(flags))
    fields['points'] = str(int(args.points))
    if complexity:
        fields['complexity'] = quoted(complexity)
    t.append_entry('Items', fields)
    note_ = text_of(args.note) if args.note else ''
    if origin:
        note_ = f'Filed from {origin}.' + (f'\n\n{note_}' if note_ else '')
    said = [add_comment(t, args.handle, note_, literal=True)] if note_ else []
    if question:
        said.append(add_comment(t, args.handle, question, literal=True))
    if complexity:
        # Only once its plan is written: another loop may take it the moment it is ready.
        t.set_field(args.handle, 'stage', quoted('ready'))
    where = f' in {t.project}' if into else ''
    print(f'filed {args.handle}{where}' + (f' for {assignee}' if assignee else '')
          + (f', flagged {", ".join(flags)}' if flags else '')
          + (' at planning' if question else f' at ready, {complexity}' if complexity else '') + ''.join(f'; {s}' for s in said))


def topic(t, args):
    """A new topic on the Discussion tab, as the template's `+ topic` button adds one: its handle is
    from the same pool as the items' - never one an item has or had, or another topic or a rule has - so a
    chip naming it is never ambiguous. It is the person's whose item the session works, OVERSEER_ITEM,
    if that item has an owner, else the account the key acts as, as the button gives it. The note, if
    any, is its first comment. The document API appends at the end of a list, where the button
    prepends; the tab's table is drag-sortable, so the topic is not lost."""
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', args.handle):
        sys.exit('a handle is short, lower case: letters, digits, - and _')
    if t.header('Discussion') is None and not t.declares('Discussion'):
        sys.exit(f'{t.project} has no Discussion tab: its template does not declare one')
    if args.handle in t.names():
        sys.exit(f'{args.handle} is taken in {t.project}, by an item, a topic or a rule')
    title = text_of(args.title)
    if not title:
        sys.exit('a topic with no title')
    note_ = text_of(args.note) if args.note else ''
    owner = owner_of(t, os.environ.get('OVERSEER_ITEM')) or t.server.me()
    stamp = quoted(now())
    t.append_entry('Discussion', {'added': stamp, 'touched_at': stamp, 'handle': quoted(args.handle),
                                  'owner': quoted(owner), 'title': quoted(title)})
    said = ''
    if note_:
        top, bottom, _ = next(e for e in t.topics() if e[2].get('handle') == args.handle)
        said = '; ' + add_comment(t, args.handle, note_, literal=True, entry=(top, bottom))
    print(f'topic {args.handle} started{said}')


def claim(t, args):
    """For a loop: the item it is about to work marked as its own, as one line of JSON - claimed, or
    refused with the template's words when another loop has it already. On a server it is the
    template's claim button pressed, which refuses an item already claimed in the same write that
    claims it, and records the account whose key pressed it in `worker_by`; the model goes to `worker`.

    An item for another account - its `for` column, `assignee` - is refused before the press: it
    may have been given to one between `next` and the claim. One for no one is given the account
    the key signs in as once it is claimed, so that it stays that bot's (item for-col).

    With --hold-only the press is all there is, whoever the item is for: a loop transcribing an
    item's voice messages holds it against other loops while it does, but that does not make the
    item its account's (item voice-tweaks).

    With --assigned-only an item must be for this account, judged as `next` judges it, so that a
    mention counts too: one for no one by now is refused (item assigned-only).

    --loop names the loop on the item, for the page and for loops of other machines, which all may
    sign in as one account; the answer's `loop` says whether the template has a field for it. With
    --again an item claimed already is the loop's own, from a session that was cut off, unless the
    field names another (item held-items)."""
    top, bottom, f = t.item(args.handle)
    loop, again = getattr(args, 'loop', None), getattr(args, 'again', False)
    held_already = claimed(f) and again and f.get('loop') in (None, '', loop)
    if claimed(f) and not held_already:
        print(json.dumps({'handle': args.handle, 'claimed': False, 'refused': TAKEN}))
        return
    hold_only = getattr(args, 'hold_only', False)
    me = None if hold_only else t.server.me()
    if not hold_only and f.get('assignee') and f['assignee'] != me:
        print(json.dumps({'handle': args.handle, 'claimed': False, 'refused': f'it is for {f["assignee"]}'}))
        return
    if not hold_only and getattr(args, 'assigned_only', False) and not f.get('assignee'):
        said = (last_said(t, top, bottom) or {}).get('body', '')
        named = bots(f, said, t.server.people(t)) if '@' in f.get('title', '') + said else []
        if me not in named:
            refused = f'it is for {", ".join(named) or "no one"}, and this loop takes only items for its own account'
            print(json.dumps({'handle': args.handle, 'claimed': False, 'refused': refused}))
            return
    try:
        if not held_already:
            t.server.event(t.name, f'{t.address_at(top)}/claim', 'click')
    except Refused as refused:
        # Only the button's own refusal says another loop has it. Any other - a template with no
        # claim button yet - is not an answer, and every item would read as taken.
        if TAKEN not in str(refused):
            sys.exit(f'the server refused the claim of {args.handle}: {refused}'.rstrip())
        print(json.dumps({'handle': args.handle, 'claimed': False, 'refused': TAKEN}))
        return
    worker = args.worker or os.environ.get('AGENT_AUTHOR')
    if worker:
        # Only for the page to show: the press above is the claim, so a name that cannot be written
        # leaves the item claimed all the same, and the loop is told so.
        try:
            t.set_field(args.handle, 'worker', worker)
        except SystemExit as e:
            print(f'{args.handle}: claimed, but its worker could not be written: {e}', file=sys.stderr)
    named = False
    if loop:
        try:
            t.set_field(args.handle, 'loop', quoted(loop))
            named = True
            if f.get('halted'):
                t.set_field(args.handle, 'halted', None)
        except SystemExit:
            # A template from before the field: the claim stands without the loop's name.
            pass
    if not hold_only and not f.get('assignee'):
        # Claimed already, by the press: a template without the column yet refuses the write, and
        # the claim stands all the same.
        try:
            t.set_field(args.handle, 'assignee', quoted(me))
        except SystemExit as e:
            print(f'{args.handle}: claimed, but it could not be given to {me}: {e}', file=sys.stderr)
    print(json.dumps({'handle': args.handle, 'claimed': True, **({'loop': named} if loop else {})}))


def halt(t, args):
    """For a loop: the item it has claimed marked as halted, its session ended before its work was
    committed - by a kill, a crash or a failure - and still the loop's, which goes on with it at its
    next start (item held-items). When it halted is kept while it stays so. Quiet when there is
    nothing to mark: the item is not claimed any more, or its template has no such field."""
    f = next((f for _, _, f in t.items() if f.get('handle') == args.handle), None)
    if f is None or not claimed(f) or f.get('loop') not in (None, '', args.loop):
        print(f'{args.handle}: nothing to mark as halted')
        return
    try:
        if args.loop and f.get('loop') != args.loop:
            t.set_field(args.handle, 'loop', quoted(args.loop))
        if not f.get('halted'):
            t.set_field(args.handle, 'halted', quoted(now()))
    except SystemExit:
        print(f'{args.handle}: its template has no field for a halted item')
        return
    print(f'{args.handle}: halted')


def release(t, args):
    """For a loop: an item it claimed let go of again. Quiet when there is nothing to let go of - the
    item is free already, or a person has closed it meanwhile, and History keeps no claim - so a
    release never stops a loop that is ending."""
    hits = [f for _, _, f in t.items() if f.get('handle') == args.handle]
    if not hits or not any(claimed(f) for f in hits):
        print(f'{args.handle}: nothing to release')
        return
    for name in ('halted', 'loop'):
        if any(f.get(name) for f in hits):
            t.set_field(args.handle, name, None)
    t.set_field(args.handle, 'working', None)
    # The template's own "" back, so the row shows no name once nobody works it.
    t.set_field(args.handle, 'worker', None)
    # The account the claim button recorded, which the row draws as a chip beside the model. A
    # template without the field yet refuses the write, and a release must not fail for that.
    try:
        t.set_field(args.handle, 'worker_by', None)
    except SystemExit as e:
        print(f'{args.handle}: released, but its worker_by could not be cleared: {e}', file=sys.stderr)
    print(f'{args.handle}: released')


def work(t, args):
    """The loop's record of one session on an item. The item may be at testing by then - the
    session put it there - so nothing about its stage is refused; only History is out of reach."""
    top, bottom, _ = t.item(args.handle)
    values = {'at': quoted(now()), 'kind': quoted(args.kind), 'model': quoted(args.model)}
    if args.moved:
        values['moved'] = quoted(args.moved)
    if args.points is not None:
        values['points'] = str(args.points)
    # Only what is not the template's own default: a nought reads as one anyway.
    for name, figure in (('cost', f'{args.cost:.2f}'), ('read', str(args.read)), ('written', str(args.written)),
                         ('output', str(args.output)), ('turns', str(args.turns)),
                         ('minutes', f'{args.minutes:.1f}'), ('lines', str(args.lines))):
        if float(figure) != 0:
            values[name] = figure
    t.add_nested(top, bottom, WORK, values)
    print(f'{args.handle}: recorded a {args.kind} session on {args.model}')


def finishable(t, f, review=None):
    """Why an open item may not be finished by the loop, or None when it may: at testing, with no
    open parts, and no person to check it first (item autoaccept) - not flagged review, manual or
    asked. On a template whose flags have no review, the rule from before it (item trusted-item):
    only an item flagged trusted. `review` says which, when the caller has read it already.

    Never one a loop has claimed: its session's work is committed and pushed before the loop lets
    go of it, and finishing it sooner frees the items after it for other loops' clones while the
    work they build on is not upstream yet (item finish-after-push)."""
    if claimed(f):
        return f'{f["handle"]} is claimed - the loop working it finishes it once its work is pushed'
    if review is None:
        review = REVIEW in t.flag_words()
    if review:
        if mine := [flag for flag in [REVIEW, *HELD] if flagged(f, flag)]:
            return f'{f["handle"]} is flagged {", ".join(mine)} - a person checks it, and finishes it'
    elif not flagged(f, TRUSTED):
        return f'{f["handle"]} is not flagged {TRUSTED} - only a person finishes it'
    if f['stage'] != 'testing':
        return f'{f["handle"]} is at {f["stage"]}, not testing - the loop finishes an item once it reaches testing'
    if parts := open_parts(t, f['handle']):
        return f'{f["handle"]} has open parts ({", ".join(parts)}) - it is finished after them'
    return None


def finish_one(t, handle):
    """The stage set to finished, then its `change` run: the server's plain write runs no handler,
    and the stage's is what moves the item to History - as a person picking it on the page does."""
    top, _, _ = t.item(handle)
    stage = f'{t.address_at(top)}/stage'
    t.set_field(handle, 'stage', quoted('finished'))
    try:
        t.server.event(t.name, stage, 'change')
    except Refused as refused:
        # Put back, rather than left at a finished stage still on the open list.
        t.set_field(handle, 'stage', quoted('testing'))
        sys.exit(f'the server would not finish {handle}: {refused}'.rstrip())
    print(f'{handle}: testing -> finished')


def finish(t, args):
    """For the loop: an item at testing that nobody is to check first (finishable), finished - its
    stage set to finished, and the template's own `on change` moves it to History, with its
    conversation and work records, and moves a parent at parts on to testing once it was the last.
    Only such an item: move refuses finished to an agent, and this is no way around it (items
    trusted-item, autoaccept).

    With no handle, every such item, one line each: finishing a part can bring its parent to
    testing, so the tracker is read again after each, as an item's address moves once one before it
    has gone to History."""
    review = REVIEW in t.flag_words()
    if args.handle:
        _, _, f = t.item(args.handle)
        if why := finishable(t, f, review):
            sys.exit(why)
        finish_one(t, args.handle)
        return
    done = set()
    while handle := next((f['handle'] for _, _, f in t.items()
                          if f['handle'] not in done and finishable(t, f, review) is None), None):
        finish_one(t, handle)
        done.add(handle)
        t.reload()


#: The pictures attach keeps, by extension, and the type each is sent as.
PICTURE_TYPES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif',
                 '.webp': 'image/webp'}
#: The sounds attach keeps - every one of SOUND - and the type each is sent as: Overseer keeps a
#: sound by its type alone, and names the file from it (AUDIO_TYPES in its app_api.rs).
SOUND_TYPES = {'.mp3': 'audio/mpeg', '.m4a': 'audio/mp4', '.aac': 'audio/aac', '.ogg': 'audio/ogg',
               '.oga': 'audio/ogg', '.opus': 'audio/opus', '.webm': 'audio/webm', '.wav': 'audio/wav',
               '.flac': 'audio/flac'}
#: The most a sound kept with a document may weigh: Overseer's AUDIO_MOST_BYTES. Checked here too,
#: so that a file too large is refused before megabytes of it are sent only to be turned away.
SOUND_MOST_BYTES = 16 * 1024 * 1024


def attach(t, args):
    """A picture or a sound kept with the tracker, for a comment to show or play: prints the path
    to write in it as `![what it is](path)`. It is sent to the server, which names it - a picture
    under `images/<project>/`, a sound under `sounds/<project>/`."""
    import base64
    file = Path(args.file)
    kind = file.suffix.lower()
    if not file.is_file() or kind not in PICTURE_TYPES and kind not in SOUND_TYPES:
        sys.exit(f'no picture or sound {file}: a .png, .jpg, .gif or .webp file, '
                 f'or one of .{", .".join(SOUND)}')
    if kind in SOUND_TYPES:
        size = file.stat().st_size
        if size > SOUND_MOST_BYTES:
            sys.exit(f'{file} is too large to keep: {size / 2**20:.1f} MB, and a sound may be at most '
                     f'{SOUND_MOST_BYTES / 2**20:.0f} MB')
        command, mime = 'save_overseer_audio', SOUND_TYPES[kind]
    else:
        command, mime = 'save_overseer_image', PICTURE_TYPES[kind]
    where = t.server.bridge(t.name, command, {
        'path': t.name, 'mime': mime, 'data': base64.b64encode(file.read_bytes()).decode('ascii')})['result']
    print(where)


#: The most a fetched .gz may unpack to: a few kilobytes of gzip can hold gigabytes.
UNPACKED_MOST_BYTES = 64 * 1024 * 1024


def fetch(t, args):
    """A plain file kept beside the tracker, such as a feedback report's state (item
    feedback-files), saved under the scratch folder - or the temporary one - by its own path, and
    where it is printed. A .gz file is unpacked, and only the unpacked one kept. Fetched anew each
    time, as a file can be replaced under its path."""
    import gzip
    import io
    import zlib
    path = args.path
    if any(p in ('', '.', '..') for p in path.split('/')) or re.search(r'[\\:\x00-\x1f]', path):
        sys.exit(f'no path of a file beside the tracker: {path!r} - give plain names separated by /, as the comment has it')
    data = t.server.kept_file(t.name, path)
    folder = Path(os.environ.get('AGENT_SCRATCH') or tempfile.gettempdir()) / 'tracker-files' / t.project
    here = folder.joinpath(*path.split('/'))
    if here.suffix.lower() == '.gz':
        here = here.with_suffix('')
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as packed:
                data = packed.read(UNPACKED_MOST_BYTES + 1)
        except (OSError, EOFError, zlib.error):
            sys.exit(f'{path} cannot be unpacked: it is not whole gzip')
        if len(data) > UNPACKED_MOST_BYTES:
            sys.exit(f'{path} is too large to unpack: more than {UNPACKED_MOST_BYTES / 2**20:.0f} MB')
    try:
        here.parent.mkdir(parents=True, exist_ok=True)
        here.write_bytes(data)
    except OSError as e:
        sys.exit(f'{path} cannot be saved in the scratch folder: {e.strerror}')
    print(here.resolve().as_posix())


def seat_key(seat):
    """A seat as the key step of an address, `[...]`: a `/` in it escaped, as the server splits an
    address at its last unescaped `/` (overseer:benchdiv), and so a `\\` too."""
    return '[' + seat.replace('\\', '\\\\').replace('/', '\\/') + ']'


def bench(t, args):
    """For a loop: its seat on the tracker's bench - `project/Bench`, the loops on Auto that wait
    for work, which the page shows beside the filter bar as their accounts' chips (item projbench).
    A seat is one loop's, `<account>@<machine>/<loop>`: `--loop` gives `<machine>/<loop>`, and the
    account is the one the key signs in as, which the loop does not always know.
    `sit` takes the seat from now; a seat already taken - by
    a run of the same loop that was killed - is left and taken again, as the list's entries cannot
    be edited. `leave` gives it up, and is quiet when there is nothing to give up. A tracker whose
    template has no bench yet is said on stderr and is no failure, so a loop never stops over it."""
    start = t.header('Bench')
    if start is None and not t.declares('Bench'):
        print(f"{t.path.name} has no bench: the server's project template is older than the bench", file=sys.stderr)
        return
    address = f'{t.root() if start is None else t.root_of(start)}/Bench'
    me = t.server.me()
    seat = f'{me}@{args.loop}'
    seated = any(f.get('seat') == seat for _, _, f in t.entries('Bench'))
    if seated:
        # The seat it must still be, so that nothing else is taken out under its key.
        t.server.call('POST', '/v1/remove', {'document': t.name, 'address': f'{address}/{seat_key(seat)}'},
                      {'fields': {'seat': {'String': seat}}})
    if args.action == 'leave':
        print(f'{seat}: left the bench' if seated else f'{seat}: not on the bench')
        return
    t.server.append(t.name, address, {'seat': {'String': seat}, 'account': {'String': me},
                                      'since': {'Timestamp': now()}})
    print(f'{seat}: on the bench')


# The lists tracker.py governs, and the template's others: what the stage rules and the loop keep,
# never appended to by `append`, wherever in an address they are named.
GOVERNED = ('Items', 'History', 'Features', 'Discussion', 'Labels', 'Milestones', 'Bench', 'People', 'people',
            'Stages', 'Complexities', 'Statuses', 'Flags', 'Standings', 'Comments', 'Work')


def own_list(t, address):
    """The address of a list the project's own document declares, from what `append` was given:
    under the root, with or without the root and a leading `/`. Refused - the command stops saying
    why - where it names a list tracker.py governs, or its first step is not something this
    document's own text declares, or is one the template it inherits has: those are the stage
    rules' and the loop's to write."""
    steps = [s for s in address.strip().strip('/').split('/') if s]
    root = t.root()
    if steps and steps[0] == root:
        steps = steps[1:]
    if not steps:
        sys.exit(f'append: no list named in {address!r} - give its address under {root}/, as '
                 f'Benchmarks/bench/bench/Benchmarks')
    governed = next((s for s in steps if s in GOVERNED or s.split('[')[0] in GOVERNED), None)
    if governed:
        sys.exit(f'append: {governed} is a list tracker.py governs - items, their conversations and the '
                 f"template's lists are written by its other commands, under the stage rules")
    first = steps[0]
    # A named element of the document's own - `tab Benchmarks (...) {` - not an entry or a field
    # of the template's that the document fills in (`- name = ...`, `- Items {`).
    declared = re.compile(rf'\s*(?:<[^>]*>|[a-z][\w-]*)\s+{re.escape(first)}\s*[({{=]')
    if not any(declared.match(line) for line in t.lines if not line.strip().startswith(('-', '//'))):
        sys.exit(f"append: {first} is not something {t.path.name} declares of its own - only a list in a part "
                 f'the project added to its tracker can be appended to')
    if t.base():
        template = t.base_tracker()
        if any(declared.match(line) for line in template.lines):
            sys.exit(f"append: {first} is the project template's, not {t.path.name}'s own")
    return '/'.join([root, *steps])


def json_fields(record, where='the record'):
    """An entry's fields as the server takes them, typed by their JSON - text String, a whole
    number Integer, any other number Float, true and false Boolean - and not by TYPES, which names
    the tracker's own fields: a project's `score` is no tracker field. An object of one server type,
    `{"Timestamp": "..."}`, is given as it is. A list of objects is a list inside the entry, kept
    apart to append once the entry is there; a null is left to the template."""
    if not isinstance(record, dict):
        sys.exit(f'append: {where} is to be a JSON object of fields')
    fields, nested = {}, {}
    for name, value in record.items():
        if value is None:
            continue
        if isinstance(value, bool):
            fields[name] = {'Boolean': value}
        elif isinstance(value, int):
            fields[name] = {'Integer': value}
        elif isinstance(value, float):
            fields[name] = {'Float': value}
        elif isinstance(value, str):
            fields[name] = {'String': value}
        elif (isinstance(value, dict) and len(value) == 1 and next(iter(value))[:1].isupper()
              and not isinstance(next(iter(value.values())), (dict, list))):
            fields[name] = value
        elif isinstance(value, list) and all(isinstance(v, dict) for v in value):
            nested[name] = value
        else:
            sys.exit(f'append: {name} in {where} is neither a value, an object of one type as '
                     '{"Timestamp": "..."}, nor a list of entries')
    return fields, nested


def append_record(t, address, record, where='the record'):
    """One entry appended to the list at `address`, then each entry of its own lists under it, as
    deep as they go; the new entry's address. The list's addresses are read before and after, as
    the server orders a list by its key or its sort and so does not put the new one last."""
    fields, nested = json_fields(record, where)
    before = set(t.server.call('GET', '/v1/node', {'document': t.name, 'address': address})
                 .get('child_addresses', []))
    after = t.server.append(t.name, address, fields).get('child_addresses', [])
    made = [a for a in after if a not in before]
    if len(made) != 1:
        sys.exit(f'append: the server did not say which entry it added to {address}')
    for name, entries in nested.items():
        for k, entry in enumerate(entries):
            append_record(t, f'{made[0]}/{name}', entry, f'{name}[{k}] of {where}')
    return made[0]


def append(t, args):
    """A record appended to a list the project's own document declares - a project's script
    keeping its results in its tracker, as Brocessor's benchmarks are - from JSON given inline or as
    @<file>: one object, its lists of objects appended under it."""
    address = own_list(t, args.list)
    try:
        record = json.loads(text_of(args.record))
    except ValueError as e:
        sys.exit(f'append: the record is not JSON: {e}')
    print(append_record(t, address, record))


def check(t, args):
    """Ask the server, which refuses any write that would not read back, for the open list."""
    # A tracker with no items yet writes no Items line; the server addresses the list the
    # template declares from the document's root then, as append_entry does.
    start = t.header('Items')
    root = t.root() if start is None else t.root_of(start)
    listed = t.server.call('GET', '/v1/node', {'document': t.name, 'address': f'{root}/Items'})
    print(f'parses: the open list has {len(listed.get("child_addresses", []))} items')


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--doc', default=DEFAULT)
    # --doc after the command as well as before it: agents write it both ways.
    doc = argparse.ArgumentParser(add_help=False)
    doc.add_argument('--doc', default=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest='command', required=True)
    command = lambda name: sub.add_parser(name, parents=[doc])
    p = command('queue'); p.add_argument('--owner'); p.add_argument('--assigned-only', action='store_true')
    p.add_argument('--takers', metavar='JSON', help='each worker the loop may be on to the tags it requires and excludes, and the levels it takes')
    p = command('next'); p.add_argument('--prefer'); p.add_argument('--owner')
    p.add_argument('--assigned-only', action='store_true'); p.add_argument('--takers', metavar='JSON')
    p = command('claim'); p.add_argument('handle'); p.add_argument('--worker')
    p.add_argument('--hold-only', action='store_true'); p.add_argument('--assigned-only', action='store_true')
    p.add_argument('--loop'); p.add_argument('--again', action='store_true')
    p = command('halt'); p.add_argument('handle'); p.add_argument('--loop')
    p = command('release'); p.add_argument('handle')
    p = command('finish'); p.add_argument('handle', nargs='?')
    p = command('show'); p.add_argument('handle'); p.add_argument('--json', action='store_true')
    command('about')
    p = command('tag'); p.add_argument('tag', nargs='?'); p.add_argument('--json', action='store_true')
    p = command('move'); p.add_argument('handle'); p.add_argument('stage')
    p.add_argument('--complexity'); p.add_argument('--note'); p.add_argument('--points', type=int)
    p.add_argument('--review', action='store_true',
                   help='flag it review too: a person checks it at testing before it closes - with a --note saying what')
    p = command('note'); p.add_argument('handle'); p.add_argument('text')
    p = command('ask'); p.add_argument('handle'); p.add_argument('question')
    p = command('ask-unpushed'); p.add_argument('handle'); p.add_argument('question')
    p = command('answered'); p.add_argument('handles', nargs='*')
    p = command('after'); p.add_argument('handle'); p.add_argument('handles', nargs='+')
    p = command('file'); p.add_argument('handle'); p.add_argument('title')
    p.add_argument('--labels'); p.add_argument('--milestones'); p.add_argument('--points', default=1); p.add_argument('--parent')
    p.add_argument('--after'); p.add_argument('--note'); p.add_argument('--ask'); p.add_argument('--into')
    p.add_argument('--complexity', help='how hard it is to build: filed at ready with it, the --note its plan, and built with no triage')
    p.add_argument('--for', dest='for_', metavar='USERNAME', help='the account the item is for, its assignee - only when told to')
    p.add_argument('--review', action='store_true',
                   help='flag it review: a person checks it at testing before it closes - with a --note saying what')
    p = command('topic'); p.add_argument('handle'); p.add_argument('title'); p.add_argument('--note')
    p = command('work'); p.add_argument('handle')
    p.add_argument('--kind', required=True); p.add_argument('--model', required=True); p.add_argument('--moved')
    p.add_argument('--points', type=int); p.add_argument('--cost', type=float, default=0.0)
    for name in ('read', 'written', 'output', 'turns', 'lines'):
        p.add_argument(f'--{name}', type=int, default=0)
    p.add_argument('--minutes', type=float, default=0.0)
    command('check')
    p = command('attach'); p.add_argument('file')
    p = command('fetch'); p.add_argument('path')
    p = command('sounds'); p.add_argument('--fetch', action='store_true')
    p = command('heard'); p.add_argument('handle'); p.add_argument('at'); p.add_argument('path')
    p.add_argument('text')
    command('people')
    command('access')
    p = command('inbox'); p.add_argument('--fetch', action='store_true')
    p = command('inbox-heard'); p.add_argument('added'); p.add_argument('path'); p.add_argument('text')
    p = command('take'); p.add_argument('added'); p.add_argument('handle'); p.add_argument('title')
    p.add_argument('--labels'); p.add_argument('--milestones'); p.add_argument('--parent'); p.add_argument('--after')
    p.add_argument('--for', dest='for_', metavar='USERNAME', help='the account the item is for, its assignee')
    p = command('inbox-drop'); p.add_argument('added')
    p = command('inbox-claim'); p.add_argument('added')
    p = command('inbox-release'); p.add_argument('added')
    p = command('spawn'); p.add_argument('rule')
    p = command('rule'); p.add_argument('rule', nargs='?')
    p = command('require'); p.add_argument('rule')
    p.add_argument('--note', required=True, help='why it is needed: kept on the rule, and given to the item made from it')
    command('projects')
    p = command('append'); p.add_argument('list'); p.add_argument('record')
    p = command('bench'); p.add_argument('action', choices=('sit', 'leave')); p.add_argument('--loop', required=True)
    args = parser.parse_args()
    if args.command == 'access':
        access(args.doc)
        return
    run = {'queue': queue, 'next': next_item, 'claim': claim, 'halt': halt, 'release': release, 'finish': finish, 'show': show, 'about': about, 'tag': tag, 'move': move,
           'note': note, 'ask': ask, 'ask-unpushed': ask_unpushed, 'answered': answered, 'after': after, 'file': file, 'topic': topic, 'work': work,
           'check': check, 'attach': attach, 'fetch': fetch, 'sounds': sounds, 'heard': heard, 'people': people, 'bench': bench,
           'append': append, 'inbox': inbox, 'inbox-heard': inbox_heard, 'take': take, 'inbox-drop': inbox_drop,
           'inbox-claim': inbox_claim, 'inbox-release': inbox_release, 'spawn': spawn,
           'rule': rule, 'require': require,
           'projects': lambda t, a: print('\n'.join(t.neighbours()))}[args.command]
    run(open_tracker(args.doc), args)


if __name__ == '__main__':
    main()
