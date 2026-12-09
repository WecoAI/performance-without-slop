"""Hydrated directory export plus list-item property-read contract probes."""
import copy
import pickle
import zlib
import random

TARGET_MODULES = ["office365.runtime.client_object"]
FIELDS = ("id", "displayName", "givenName", "surname", "mail", "userPrincipalName",
          "jobTitle", "department", "officeLocation", "accountEnabled", "createdDateTime",
          "city", "country", "companyName", "usageLocation", "preferredLanguage", "employeeId")


class DirectoryInputs(list):
    """Copy records independently while retaining the shared offline service context."""
    def __deepcopy__(self, memo):
        memo[id(context)] = context
        result = DirectoryInputs()
        memo[id(self)] = result
        result.extend(copy.deepcopy(user, memo) for user in self)
        return result


def setup():
    global User, ListItem, ClientObject, context, profile, columns, Probe
    from office365.directory.users.user import User
    from office365.sharepoint.listitems.listitem import ListItem
    from office365.runtime.client_object import ClientObject
    from office365.migration.offline import offline_context
    from office365.runtime.odata.v4.json_format import V4JsonFormat
    from office365.runtime.types.odata_property import odata, NotSupportedInVersion
    context = offline_context()
    profile = V4JsonFormat("minimal")
    columns = tuple(ListItem._schema.columns)

    class Probe(ClientObject):
        @odata(name="computedValue", beta="previewComputed")
        @property
        def computed_value(self):
            return self.properties.get("computedValue", 3) * 2

        @property
        def fallback_value(self):
            return 42

        @odata(name="unavailable")
        @property
        def unavailable(self):
            raise NotSupportedInVersion("unavailable", "v1.0", "beta")

        @property
        def broken(self):
            raise ValueError("getter failed")


def make_inputs(seed, split="dev"):
    rng = random.Random(seed)
    users = DirectoryInputs()
    for i in range(18000):
        row = dict(zip(FIELDS, (f"tenant-user-{seed}-{i}", f"Alex {i}", "Alex", "Morgan",
                   f"u{i}@example.org", f"u{i}@example.org", "Analyst",
                   rng.choice(("Finance", "Engineering")), "London", bool(i % 3),
                   "2024-03-02T09:14:22Z", "London", "UK", "Example", "GB", "en-GB", f"E{i}")))
        if i % 19 == 0:
            row["mail"] = None
        user = User(context)
        profile.hydrate(user, row, persist_changes=False)
        users.append(user)
    return users


def capture(obj, name, default=None):
    try:
        return ("value", obj.get_property(name, default))
    except Exception as exc:
        return ("exception", type(exc).__module__, type(exc).__qualname__, str(exc))


def probes():
    result = []
    for row in ({"FileRef": "/sites/x/Shared Documents/a.txt", "Title": "A"},
                {"UniqueId": "8f2b1c9d-0000-0000-0000-000000000000", "File_x0020_Type": "txt", "ID": 7},
                {}, {"Title": None, "ID": 0}):
        item = ListItem(context)
        item.properties.update(row)
        values = [(name, capture(item, name)) for name in columns]
        result.append((values, list(item.properties.items()), item.to_json()))
        nav = item.get_property("ParentList")
        result.append((type(nav).__module__, type(nav).__qualname__,
                       nav is item.properties["ParentList"], nav is item.get_property("ParentList"),
                       capture(item, "OData__dlc_DocIdUrl")))
    obj = Probe(context)
    for row in ({}, {"computedValue": 7, "fallbackValue": None, "unknown": False, "unavailable": "stored"}):
        obj.properties.clear()
        obj.properties.update(row)
        for name in ("computedValue", "previewComputed", "unavailable", "fallbackValue", "unknown", "broken", "", "unknownField"):
            for default in (None, False, 0, "missing"):
                result.append((name, default, capture(obj, name, default), list(obj.properties.items())))
    return result


def run(inputs):
    """Timed: get_property over the hydrated directory, the call the export makes."""
    rows = [tuple(user.get_property(name) for name in FIELDS) for user in inputs]
    return rows, [user.properties for user in inputs]


def normalize(out):
    # List-item and Probe contracts run after the clock. Protocol 5 preserves
    # scalar/container types, enums, dates, field ordering, object state and aliasing.
    rows, props = out
    full = (rows, probes(), props)
    return zlib.compress(pickle.dumps(full, protocol=5), level=1).hex()
