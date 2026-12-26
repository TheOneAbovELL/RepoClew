"""References inside configuration and data languages: what must be found, and what only looks like it."""

from __future__ import annotations

import time

import pytest
from test_incremental import Project, result
from test_linking import Graph


def refs(files: dict[str, str], *kinds: str) -> dict[tuple[str, str], float]:
    """("file:line", "file:name") -> confidence. A target without a name is a whole file."""
    g = Graph(files)
    assert all(e.provenance and 0 < e.confidence <= 1 and e.line > 0 for e in g.linked.edges)
    return {(f"{e.src_file}:{e.line}", f"{e.dst_file}:{g.files[e.dst_file].symbols[e.dst_symbol[1]].name if e.dst_symbol else ''}"): e.confidence for e in g.linked.edges if e.kind in (kinds or ("references",))}


# ---- Terraform and HCL ------------------------------------------------------------------------
TERRAFORM = {
    "infra/variables.tf": 'variable "region" {\n  default = "eu"\n}\nvariable "size" {}\n',
    "infra/main.tf": 'locals {\n  name = "shop-${var.region}"\n}\ndata "aws_ami" "base" {}\nresource "aws_instance" "web" {\n  ami  = data.aws_ami.base.id\n  tags = { Name = local.name }\n  # size = var.size\n  note = "var.size"\n}\n'
                     'module "net" {\n  source = "./net"\n  cidr   = "10.0.0.0/8"\n}\noutput "address" {\n  value = [aws_instance.web.id, module.net.subnet, aws_instance.other.id]\n}\n',
    "infra/terraform.tfvars": 'region = "us"\nunknown = 1\n',
    "infra/net/main.tf": 'variable "cidr" {}\nvariable "region" {}\noutput "subnet" {\n  value = var.cidr\n}\n',
    "other/main.tf": 'resource "aws_instance" "web" {\n  size = var.size\n}\n',
}


def test_terraform_names_stay_in_their_folder():
    got = refs(TERRAFORM)
    assert got == {
        ("infra/main.tf:2", "infra/variables.tf:var.region"): 1.0, ("infra/main.tf:6", "infra/main.tf:data.aws_ami.base"): 1.0, ("infra/main.tf:7", "infra/main.tf:local.name"): 1.0,
        ("infra/main.tf:13", "infra/net/main.tf:var.cidr"): 1.0, ("infra/main.tf:16", "infra/main.tf:resource.aws_instance.web"): 1.0, ("infra/main.tf:16", "infra/main.tf:module.net"): 1.0,
        ("infra/main.tf:16", "infra/net/main.tf:output.subnet"): 1.0, ("infra/terraform.tfvars:1", "infra/variables.tf:var.region"): 0.95, ("infra/net/main.tf:4", "infra/net/main.tf:var.cidr"): 1.0,
    }  # not var.size: a comment, a text, and another module that has no such variable
    assert refs(TERRAFORM, "imports") == {("infra/main.tf:12", "infra/net/main.tf:"): 1.0}


def test_terraform_references_name_the_block_around_them():
    g = Graph(TERRAFORM)
    assert "infra/main.tf:locals.local.name" in g.to("resource.aws_instance.web", "references") and "infra/variables.tf:var.region" in g.to("locals.local.name", "references")


def test_other_hcl_files_stand_alone():
    files = {"a.hcl": 'locals {\n  root = "x"\n}\ninputs = {\n  path = local.root\n  more = local.far\n}\n', "b.hcl": 'locals {\n  far = 1\n}\n'}
    assert refs(files) == {("a.hcl:5", "a.hcl:local.root"): 1.0}


# ---- GraphQL and Protocol Buffers ----------------------------------------------------------------
def test_graphql_types_across_files():
    files = {"api/order.graphql": 'interface Node { id: ID! }\n"""A Customer in a text"""\ntype Order implements Node {\n  id: ID!\n  owner(filter: Filter): [Customer!]!\n  # Money\n}\nunion Hit = Order | Customer\nextend type Query {\n  orders: Order\n}\n',
             "api/customer.graphql": "type Customer { name: String, state: State }\nenum State { NEW }\ninput Filter { state: State }\nscalar Money\ntype Query { a: Int }\n",
             "web/orders.graphql": "query Orders($f: Filter) {\n  orders { ...Row }\n}\nfragment Row on Order { id }\n"}
    got = refs(files)
    assert {k: v for k, v in got.items() if k[0].startswith("api/")} == {
        ("api/order.graphql:5", "api/customer.graphql:Filter"): 0.95, ("api/order.graphql:5", "api/customer.graphql:Customer"): 0.95, ("api/order.graphql:8", "api/order.graphql:Order"): 1.0, ("api/order.graphql:8", "api/customer.graphql:Customer"): 0.95,
        ("api/order.graphql:9", "api/customer.graphql:Query"): 0.95, ("api/order.graphql:10", "api/order.graphql:Order"): 1.0, ("api/customer.graphql:1", "api/customer.graphql:State"): 1.0, ("api/customer.graphql:3", "api/customer.graphql:State"): 1.0}
    assert got[("web/orders.graphql:2", "web/orders.graphql:Row")] == 1.0 and got[("web/orders.graphql:4", "api/order.graphql:Order")] == 0.8
    assert refs(files, "implements") == {("api/order.graphql:3", "api/order.graphql:Node"): 1.0}


def test_graphql_name_in_two_schemas_is_left_alone():
    files = {"a/s.graphql": "type Money { n: Int }\n", "b/s.graphql": "type Money { n: Int }\n", "c/s.graphql": "type Bill { sum: Money }\n", "a/t.graphql": "type Bag { sum: Money }\n"}
    assert refs(files) == {("a/t.graphql:1", "a/s.graphql:Money"): 0.8}


PROTO = {
    "shop/v1/order.proto": 'syntax = "proto3";\npackage shop.v1;\nimport "shop/v1/money.proto";\nimport "base/all.proto";\nmessage Order {\n  message Line { Money price = 1; }\n  repeated Line lines = 1;\n  .shop.v1.Money total = 2;\n  map<string, base.Tag> tags = 3;\n  State state = 4; // Hidden\n  string text = 5;\n  Hidden h = 6;\n}\nenum State { NEW = 0; }\n'
                           "service Orders {\n  rpc Get (Line) returns (stream Order);\n  rpc Pay (Order.Line) returns (base.Tag);\n}\n",
    "shop/v1/money.proto": 'syntax = "proto3";\npackage shop.v1;\nmessage Money { int64 n = 1; }\n',
    "shop/v2/money.proto": 'syntax = "proto3";\npackage shop.v2;\nmessage Money { int64 n = 1; }\nmessage Hidden {}\n',
    "base/all.proto": 'syntax = "proto3";\npackage base;\nimport public "base/tag.proto";\n',
    "base/tag.proto": 'syntax = "proto3";\npackage base;\nmessage Tag {}\nmessage Line {}\n',
}


def test_proto_names_follow_packages_and_nesting():
    f = "shop/v1/order.proto"
    assert refs(PROTO) == {
        (f"{f}:6", "shop/v1/money.proto:Money"): 0.95, (f"{f}:7", f"{f}:Line"): 1.0, (f"{f}:8", "shop/v1/money.proto:Money"): 0.95, (f"{f}:9", "base/tag.proto:Tag"): 0.95, (f"{f}:10", f"{f}:State"): 1.0,
        (f"{f}:16", f"{f}:Order"): 1.0, (f"{f}:17", f"{f}:Line"): 1.0, (f"{f}:17", "base/tag.proto:Tag"): 0.95,
    }  # Hidden is not imported, and a rpc outside Order does not see Line


# ---- containers and pipelines --------------------------------------------------------------------
DOCKER = """ARG NODE=20
FROM node:${NODE} AS base
ENV HOME_DIR=/srv
FROM base AS build
ARG NODE
ARG TOKEN MODE=x
# $TOKEN in a comment
COPY package.json app/ ./
RUN echo $TOKEN $HOME_DIR '$MODE' $NODE \\
  && MODE=2 && echo $MODE
FROM nginx
COPY --from=build /out /srv
COPY --from=nginx:1 /a /b
COPY --from=0 /a /b
RUN echo $TOKEN
CMD ["echo", "$HOME_DIR"]
"""


def test_dockerfile_stages_and_variables():
    g = Graph({"web/Dockerfile": DOCKER})
    names = [(s.name, s.start_line) for s in g.files["web/Dockerfile"].symbols]
    got = {(e.line, names[e.dst_symbol[1]]) for e in g.linked.edges if e.kind == "references"}
    assert got == {(2, ("NODE", 1)), (4, ("base", 2)), (5, ("NODE", 1)), (9, ("TOKEN", 6)), (9, ("HOME_DIR", 3)), (9, ("NODE", 5)), (12, ("build", 4)), (14, ("base", 2))}


def test_files_copied_into_an_image():
    files = {"web/Dockerfile": "FROM node\nCOPY package.json missing.json ./\nCOPY https://x.y/z.js /\n", "web/package.json": "{}\n", "docker/api.Dockerfile": "FROM python\nCOPY app.py /srv/\n", "app.py": "x = 1\n", "docker/app.py": "x = 1\n"}
    assert refs(files) == {("web/Dockerfile:2", "web/package.json:"): 0.8}  # two files fit the other one
    files["compose.yaml"] = "services:\n  api:\n    build:\n      context: .\n      dockerfile: docker/api.Dockerfile\n  web:\n    build: ./web\n"
    assert refs(files) == {("web/Dockerfile:2", "web/package.json:"): 0.95, ("docker/api.Dockerfile:2", "app.py:"): 0.95}


def test_yaml_anchors_merge_keys_and_services():
    files = {"compose.yaml": "x-base: &base\n  restart: always\nservices:\n  api:\n    <<: *base\n    image: a\n    depends_on: [db]\n    note: 'uses *base and db'\n  db:\n    image: b\n  web:\n    depends_on:\n      - api\n      - gone\n"}
    assert refs(files) == {("compose.yaml:5", "compose.yaml:base"): 1.0, ("compose.yaml:7", "compose.yaml:db"): 1.0, ("compose.yaml:13", "compose.yaml:api"): 1.0}
    g = Graph(files)
    assert {(e.label, g.name(e.src_symbol)) for e in g.linked.edges if e.kind == "references"} == {("merged in", "services.api"), ("starts after", "services.api"), ("starts after", "services.web")}
    two = {"a.yaml": "a: &x 1\nb: *x\n---\nc: *x\n"}  # an anchor ends with its document
    assert refs(two) == {("a.yaml:2", "a.yaml:x"): 1.0}


def test_workflow_jobs_and_local_actions():
    flow = "on: push\njobs:\n  build:\n    runs-on: x\n    steps:\n      - uses: ./.github/actions/setup\n      - uses: actions/checkout@v4\n      - run: echo needs build\n  test:\n    needs: build\n    runs-on: x\n  ship:\n    needs: [build, test, gone]\n    if: needs.test.result == 'success'\n    uses: ./.github/workflows/ship.yml\n"
    files = {".github/workflows/ci.yml": flow, ".github/workflows/ship.yml": "on: workflow_call\njobs:\n  build:\n    runs-on: x\n", ".github/actions/setup/action.yml": "name: setup\nruns:\n  using: composite\n  steps: []\n"}
    f = ".github/workflows/ci.yml"
    assert refs(files) == {(f"{f}:6", ".github/actions/setup/action.yml:"): 1.0, (f"{f}:10", f"{f}:build"): 1.0, (f"{f}:13", f"{f}:build"): 1.0, (f"{f}:13", f"{f}:test"): 1.0, (f"{f}:14", f"{f}:test"): 1.0, (f"{f}:15", ".github/workflows/ship.yml:"): 1.0}
    assert refs(files, "imports") == {(f"{f}:6", ".github/actions/setup/action.yml:"): 1.0, (f"{f}:15", ".github/workflows/ship.yml:"): 1.0}


# ---- schemas, XML, settings ---------------------------------------------------------------------------
def test_pointers_in_yaml_and_json():
    api = "openapi: 3.0.0\npaths:\n  /orders:\n    get:\n      schema:\n        $ref: '#/components/schemas/Order'\ncomponents:\n  schemas:\n    Order:\n      properties:\n        sum: {$ref: 'common.json#/definitions/Money'}\n        far: {$ref: 'https://x.y/z.json'}\n        gone: {$ref: '#/components/schemas/Gone'}\n        text: 'Order'\n"
    files = {"api/openapi.yaml": api, "api/common.json": '{\n  "definitions": {\n    "Money": {"type": "object"},\n    "Bill": {"properties": {"sum": {"$ref": "#/definitions/Money"}}},\n    "All": {"$ref": "sub/all.json"}\n  }\n}\n', "api/sub/all.json": "{}\n", "common.json": '{"definitions": {"Money": {}}}\n'}
    assert refs(files) == {("api/openapi.yaml:6", "api/openapi.yaml:Order"): 1.0, ("api/openapi.yaml:11", "api/common.json:Money"): 1.0, ("api/common.json:4", "api/common.json:Money"): 1.0, ("api/common.json:5", "api/sub/all.json:"): 1.0}
    assert refs(files, "imports") == {("api/openapi.yaml:11", "api/common.json:"): 1.0, ("api/common.json:5", "api/sub/all.json:"): 1.0}


def test_xml_ids_and_imports():
    files = {"conf/app.xml": '<beans>\n  <import resource="data.xml"/>\n  <!-- <ref bean="store"/> -->\n  <bean id="shop" class="Shop">\n    <property name="store" ref="store"/>\n    <property name="x" value="shop"/>\n  </bean>\n  <bean id="page" parent="shop"/>\n  <bean id="odd"><property name="y" ref="hidden"/></bean>\n</beans>\n',
             "conf/data.xml": '<beans>\n  <bean id="store" class="Store"/>\n</beans>\n', "conf/far.xml": '<beans><bean id="hidden"/><bean id="store"/></beans>\n',
             "app/App.csproj": '<Project>\n  <ItemGroup>\n    <ProjectReference Include="..\\lib\\Lib.csproj" />\n  </ItemGroup>\n</Project>\n', "lib/Lib.csproj": "<Project></Project>\n",
             "pom.xml": "<project>\n  <modules><module>core</module></modules>\n</project>\n", "core/pom.xml": "<project></project>\n"}
    assert refs(files) == {("conf/app.xml:5", "conf/data.xml:store"): 0.95, ("conf/app.xml:8", "conf/app.xml:shop"): 1.0}
    assert refs(files, "imports") == {("conf/app.xml:2", "conf/data.xml:"): 1.0, ("app/App.csproj:3", "lib/Lib.csproj:"): 1.0, ("pom.xml:2", "core/pom.xml:"): 1.0}
    assert {s.name for s in Graph(files).files["conf/app.xml"].symbols} == {"shop", "page", "odd"}


def test_settings_that_use_settings():
    files = {"src/application.properties": "app.home=/srv\n# ${app.home}\napp.logs=${app.home}/logs\napp.other=${HOME:/x}\n", "src/application-dev.properties": "app.data=${app.home}/data\n", "lib/application.properties": "a.b=${app.home}\n",
             "tool.ini": "[DEFAULT]\nroot = /srv\n[paths]\nlogs = %(root)s/logs\n[mail]\nhost = ${paths:logs}\n; ${paths:logs}\n", "nginx.conf": "server {\n  set $x = 1;\n}\n"}
    assert refs(files) == {("src/application.properties:3", "src/application.properties:app.home"): 1.0, ("src/application-dev.properties:1", "src/application.properties:app.home"): 0.95, ("tool.ini:4", "tool.ini:root"): 1.0, ("tool.ini:6", "tool.ini:logs"): 1.0}
    g = Graph(files)
    assert [(s.name, s.kind, g.name(("tool.ini", i))) for i, s in enumerate(g.files["tool.ini"].symbols)][2:4] == [("paths", "section", "paths"), ("logs", "key", "paths.logs")] and not g.files["nginx.conf"].symbols


# ---- styles --------------------------------------------------------------------------------------------
STYLE = "@import 'base.css';\n.btn { color: var(--main); animation: spin 1s linear; }\n.btn:hover { color: var(--gone) }\n/* .ghost { --ghost: 1 } */\n.card .title { top: 0 }\n@keyframes spin { from { top: 0 } }\n"


def test_styles_and_the_pages_that_use_them():
    files = {"web/style.css": STYLE, "web/base.css": ":root { --main: red; }\n.box { top: 0 }\n", "web/index.html": '<link rel="stylesheet" href="style.css">\n<div class="btn box ghost btn-large">btn</div>\n<!-- <p class="title"> -->\n<p title="title" class="title"></p>\n',
             "web/Card.jsx": 'import "./style.css";\nimport css from "./card.module.css";\nexport function Card() {\n  // className="box"\n  return <p className="btn" title="box">{css.wide}{css.gone}</p>;\n}\n', "web/card.module.css": ".wide { top: 0 }\n",
             "web/Far.jsx": 'export function Far() {\n  return <p className={"title flex"} />;\n}\n'}
    assert refs(files) == {
        ("web/style.css:2", "web/base.css:--main"): 0.95, ("web/style.css:2", "web/style.css:spin"): 1.0, ("web/index.html:2", "web/style.css:.btn"): 0.95, ("web/index.html:2", "web/base.css:.box"): 0.95, ("web/index.html:4", "web/style.css:.card .title"): 0.95,
        ("web/Card.jsx:5", "web/style.css:.btn"): 0.95, ("web/Card.jsx:5", "web/card.module.css:.wide"): 1.0, ("web/Far.jsx:2", "web/style.css:.card .title"): 0.7}
    assert "web/style.css:.btn" in Graph(files).to("Card", "references")


def test_properties_that_themes_set_again_are_not_certain():
    files = {"a.css": ":root { --c: red }\n.dark { --c: blue }\np { color: var(--c) }\n", "b.css": ":root { --d: 1 }\n", "c.css": ":root { --d: 2 }\n", "d.css": "p { top: var(--d) }\n", "x.css": ".same { top: 0 }\n", "y.css": ".same { top: 1px }\n", "p.html": '<p class="same"></p>\n'}
    assert refs(files) == {("a.css:3", "a.css:--c"): 0.8}


# ---- stored data ------------------------------------------------------------------------------------------
def test_prisma_types_of_fields():
    files = {"a/schema.prisma": "enum State {\n  NEW\n}\nmodel User {\n  id Int @id\n  bills Bill[]\n}\nmodel Bill {\n  user User @relation(fields: [uid], references: [id])\n  state State // Gone\n  uid Int\n}\n", "b/schema.prisma": "model User {\n  id Int @id\n  state State\n  notes Note[]\n}\nmodel Note {\n  user User\n}\n"}
    f = "a/schema.prisma"
    assert refs(files) == {(f"{f}:6", f"{f}:Bill"): 1.0, (f"{f}:9", f"{f}:User"): 1.0, (f"{f}:10", f"{f}:State"): 1.0, ("b/schema.prisma:4", "b/schema.prisma:Note"): 1.0, ("b/schema.prisma:7", "b/schema.prisma:User"): 1.0}
    assert {(s.split(":")[0], d.split(":")[0]) for s, d in refs(files, "relates")} == {("a/schema.prisma",) * 2, ("b/schema.prisma",) * 2}  # each schema keeps to itself


SQL = """CREATE TABLE customers (id int PRIMARY KEY);
CREATE TABLE orders (
  id int PRIMARY KEY,
  customer_id int REFERENCES customers(id),
  FOREIGN KEY (id) REFERENCES public.customers (id)
);
-- CREATE VIEW x AS SELECT * FROM orders;
CREATE VIEW recent AS
WITH customers_new AS (SELECT * FROM orders)
SELECT 'customers' FROM customers_new;
CREATE FUNCTION note() RETURNS trigger AS $$
BEGIN
  INSERT INTO log VALUES (1);
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER noted AFTER INSERT ON orders FOR EACH ROW EXECUTE FUNCTION note();
CREATE FUNCTION total() RETURNS int AS 'SELECT count(*) FROM orders' LANGUAGE sql;
"""


def test_sql_views_functions_and_triggers():
    files = {"db/one.sql": SQL, "db/two.sql": "CREATE TABLE log (id int);\nALTER TABLE orders ADD CONSTRAINT c FOREIGN KEY (id) REFERENCES log (id);\n"}
    f = "db/one.sql"
    assert refs(files, "queries") == {(f"{f}:9", f"{f}:orders"): 1.0, (f"{f}:13", "db/two.sql:log"): 0.95, (f"{f}:18", f"{f}:orders"): 0.85}
    assert refs(files) == {(f"{f}:4", f"{f}:customers"): 1.0, (f"{f}:5", f"{f}:customers"): 1.0, (f"{f}:17", f"{f}:orders"): 1.0, (f"{f}:17", f"{f}:note"): 1.0, ("db/two.sql:2", f"{f}:orders"): 0.95, ("db/two.sql:2", "db/two.sql:log"): 1.0}
    g = Graph(files)
    assert [(e.line, e.label) for e in g.linked.edges if e.kind == "references" and "→" in e.label] == [(4, "customer_id → customers.id"), (5, "id → customers.id"), (2, "id → log.id")]
    assert {(g.name(e.src_symbol), e.label) for e in g.linked.edges if e.kind == "queries"} == {("recent", "reads"), ("note", "writes"), ("total", "reads")}


def test_links_in_documents():
    files = {"README.md": "# Shop\n\nSee [setup](docs/setup.md#first-steps), [code](app.py#L2) and `[no](docs/other.md)`.\n\n```\n[no](docs/other.md)\n```\n\n[web](https://x.y/docs/other.md) [gone](gone.md) [up](#shop)\n", "docs/setup.md": "# Setup\n## First `steps`\n[home](../README.md) [short](other)\n", "docs/other.md": "# Other\n", "app.py": "x = 1\n"}
    assert refs(files) == {("README.md:3", "docs/setup.md:First `steps`"): 1.0, ("README.md:3", "app.py:"): 1.0, ("README.md:9", "README.md:Shop"): 1.0, ("docs/setup.md:3", "README.md:"): 1.0, ("docs/setup.md:3", "docs/other.md:"): 0.85}


# ---- updates and hostile input ------------------------------------------------------------------------------
CHANGES = [
    (TERRAFORM, "infra/variables.tf", 'variable "area" {}\n', "infra/main.tf"), (PROTO, "shop/v1/money.proto", 'syntax = "proto3";\npackage shop.v1;\nmessage Cash {}\n', "shop/v1/order.proto"),
    ({"a.css": STYLE, "base.css": ":root { --main: red }\n", "i.html": '<link href="a.css"><p class="btn"></p>'}, "a.css", ".other { top: 0 }\n", "i.html"),
    ({"a.graphql": "type A { b: B }\n", "b.graphql": "type B { n: Int }\n"}, "b.graphql", None, "a.graphql"), ({"a.md": "[x](b.md#one)\n", "b.md": "# One\n"}, "b.md", "# Two\n", "a.md"),
    ({"a.sql": "CREATE TABLE a (id int);\n", "b.sql": "CREATE VIEW v AS SELECT * FROM a;\n"}, "a.sql", "CREATE TABLE b (id int);\n", "b.sql"),
]


@pytest.mark.parametrize("files,path,text,affected", CHANGES)
def test_an_update_gives_the_same_as_a_fresh_import(files, path, text, affected):
    project = Project({p: s.encode() for p, s in files.items()})
    first = project.link()
    project.put(path, text)
    again = project.link(first.state)
    assert result(again) == result(project.link()) and affected in again.changed


HOSTILE = {
    "a.tf": "x = " + "a." * 60_000 + "b\n", "b.tf": 'resource "a" "b" {}\n' * 3000 + "x = [" + "a.b.c," * 15_000 + "]\n", "Dockerfile": "FROM a\nARG X\nRUN " + "$X " * 60_000 + "'" * 9_999 + "\n", "Dockerfile.b": "FROM a\nCOPY " + "a " * 100_000 + "b\nRUN " + "<<A " * 20_000 + "\n",
    "a.yaml": "a: &a 1\nb: [" + "*a," * 40_000 + "]\n", "a.json": '{"$ref": "' + "#/" * 80_000 + '"}', "a.xml": "<a>" * 3000 + "</a>" * 3000, "b.xml": "<a " + 'ref="x" ' * 20_000 + "/>", "a.ini": ("a" * 100_000 + "\n") * 2 + "${" * 60_000, "b.ini": "a = " + "${a}" * 40_000 + "\n" + " " * 90_000 + "=",
    "a.css": ".a" * 40_000 + "{top:0}", "b.css": ".a{color:var(--x)}" * 9000, "a.html": '<p class="' + "a " * 60_000 + '">', "a.md": "](" * 80_000 + "`" * 9_999, "b.md": "# a\n" * 9000 + "[" * 50_000, "a.sql": "SELECT * FROM a, " + "b," * 30_000 + "c;", "a.proto": "message A {" * 200 + "a.b.C x = 1;" + "}" * 200,
    "a.graphql": "type A { b: B }\n" * 6000, "a.prisma": "model A {\n" + "  a" + " " * 60_000 + "B\n}\n", "a.jsx": "const a = <p className='" + "a " * 50_000 + "'/>;",
}


@pytest.mark.parametrize("path", HOSTILE)
def test_hostile_files_take_no_time(path):
    begun = time.perf_counter()
    Graph({path: HOSTILE[path]})
    assert time.perf_counter() - begun < 8
