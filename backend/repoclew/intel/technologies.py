"""General knowledge about widely used technologies, in plain words, and how each one is recognised.

Nothing here is read from a repository. An entry is shown only when the files of a repository prove that it is used, and a
technology that has no entry is named as unknown instead of being explained from its name.

``keys`` holds the names of packages and imports by ecosystem (py, js, jvm, go, rs, rb, php, net, dart, hex, swift), ``images`` the names of
container images, and ``files`` a pattern for files that only this tool reads. The words are in ``texts/en/technologies.json``. What each
technology is was compared with the official page named here on 26 December 2026; limits and usual faults were reviewed, and
looked up where they depend on a version. ``terms`` is written as "Term: explanation | Term: explanation".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cached_property, lru_cache

from .texts import table

LEVELS = ("beginner", "learner", "intermediate", "advanced", "deep")


@dataclass(frozen=True)
class Technology:
    id: str
    name: str
    kind: str  # language | framework | library | database | service | tool | platform
    group: str  # what it does in a system: server, interface, orm, database, cache, queue, test, build, ...
    docs: str  # its official page
    plain: str  # what it is, for someone who has never programmed
    exact: str  # what it is, for someone who programs
    why: str
    without: str
    terms: str
    limits: str  # what it does and does not guarantee
    fails: str  # how it usually goes wrong
    analogy: str = ""
    keys: str = ""
    images: str = ""
    files: str = ""

    @cached_property
    def names(self) -> list[tuple[str, str]]:
        """(ecosystem, package name) in lower case."""
        return [(eco, name) for part in self.keys.split() for eco, _, rest in [part.partition(":")] for name in rest.split(",") if name]

    @cached_property
    def concepts(self) -> list[tuple[str, str]]:
        return [(a.strip(), b.strip()) for x in self.terms.split(" | ") for a, _, b in [x.partition(": ")] if b]


def _t(key: str, *args: str, **more: str) -> Technology:
    return Technology(key, *args, **table("technologies")[key], **more)


_ENTRIES = [
    _t("python", "Python", "language", "language", "https://docs.python.org/3/faq/general.html"),
    _t("javascript", "JavaScript", "language", "language", "https://developer.mozilla.org/en-US/docs/Web/JavaScript"),
    _t("typescript", "TypeScript", "language", "language", "https://www.typescriptlang.org/", keys="js:typescript", files=r"(^|/)tsconfig(\.\w+)?\.json$"),
    _t("java", "Java", "language", "language", "https://dev.java/learn/"),
    _t("go", "Go", "language", "language", "https://go.dev/doc/"),
    _t("php", "PHP", "language", "language", "https://www.php.net/manual/en/introduction.php"),
    _t("ruby", "Ruby", "language", "language", "https://www.ruby-lang.org/en/about/"),
    _t("csharp", "C#", "language", "language", "https://learn.microsoft.com/en-us/dotnet/csharp/tour-of-csharp/overview"),
    _t("c", "C", "language", "language", "https://www.open-std.org/jtc1/sc22/wg14/"),
    _t("cpp", "C++", "language", "language", "https://isocpp.org/tour"),
    _t("rust", "Rust", "language", "language", "https://www.rust-lang.org/"),
    _t("kotlin", "Kotlin", "language", "language", "https://kotlinlang.org/docs/getting-started.html"),
    _t("swift", "Swift", "language", "language", "https://www.swift.org/about/"),
    _t("dart", "Dart", "language", "language", "https://dart.dev/overview"),
    _t("sql", "SQL", "language", "language", "https://www.postgresql.org/docs/current/tutorial-sql-intro.html"),
    _t("html", "HTML", "language", "language", "https://developer.mozilla.org/en-US/docs/Web/HTML"),
    _t("css", "CSS", "language", "language", "https://developer.mozilla.org/en-US/docs/Web/CSS"),
    _t("scss", "Sass", "language", "language", "https://sass-lang.com/documentation/", keys="js:sass,node-sass"),
    _t("r", "R", "language", "language", "https://www.r-project.org/about.html"),
    _t("scala", "Scala", "language", "language", "https://docs.scala-lang.org/tour/tour-of-scala.html"),
    _t("bash", "Shell scripts", "language", "language", "https://www.gnu.org/software/bash/manual/html_node/What-is-Bash_003f.html"),
    _t("powershell", "PowerShell", "language", "language", "https://learn.microsoft.com/en-us/powershell/scripting/overview"),
    _t("lua", "Lua", "language", "language", "https://www.lua.org/about.html"),
    _t("elixir", "Elixir", "language", "language", "https://hexdocs.pm/elixir/introduction.html"),
    _t("solidity", "Solidity", "language", "language", "https://docs.soliditylang.org/en/latest/"),
    _t("jupyter", "Jupyter notebooks", "tool", "machine learning", "https://docs.jupyter.org/en/latest/", files=r"\.ipynb$"),
    _t("phoenix", "Phoenix", "framework", "server", "https://www.phoenixframework.org/", keys="hex:phoenix,phoenix_live_view"),
    _t("ecto", "Ecto", "library", "orm", "https://hexdocs.pm/ecto/Ecto.html", keys="hex:ecto,ecto_sql,phoenix_ecto"),
    _t("hono", "Hono", "framework", "server", "https://hono.dev/docs/", keys="js:hono,@hono"),
    _t("remix", "Remix", "framework", "server", "https://v2.remix.run/docs", keys="js:@remix-run"),
    _t("astro", "Astro", "framework", "server", "https://docs.astro.build/en/concepts/why-astro/", keys="js:astro,@astrojs", files=r"(^|/)astro\.config\.\w+$"),
    _t("trpc", "tRPC", "library", "api", "https://trpc.io/docs/concepts", keys="js:@trpc"),
    _t("tauri", "Tauri", "framework", "interface", "https://v2.tauri.app/start/", keys="js:@tauri-apps rs:tauri", files=r"(^|/)tauri\.conf\.json$"),
    _t("jetpack-compose", "Jetpack Compose", "framework", "interface", "https://developer.android.com/compose", keys="jvm:androidx.compose"),
    _t("swiftui", "SwiftUI", "framework", "interface", "https://developer.apple.com/documentation/swiftui", keys="swift:swiftui"),
    _t("room", "Room", "library", "orm", "https://developer.android.com/training/data-storage/room", keys="jvm:androidx.room"),
    _t("fastapi", "FastAPI", "framework", "server", "https://fastapi.tiangolo.com/", keys="py:fastapi"),
    _t("flask", "Flask", "framework", "server", "https://flask.palletsprojects.com/", keys="py:flask"),
    _t("django", "Django", "framework", "server", "https://docs.djangoproject.com/en/stable/intro/overview/", keys="py:django"),
    _t("express", "Express", "framework", "server", "https://expressjs.com/", keys="js:express"),
    _t("fastify", "Fastify", "framework", "server", "https://fastify.dev/", keys="js:fastify,@fastify"),
    _t("koa", "Koa", "framework", "server", "https://koajs.com/", keys="js:koa,@koa"),
    _t("nestjs", "NestJS", "framework", "server", "https://docs.nestjs.com/", keys="js:@nestjs"),
    _t("nextjs", "Next.js", "framework", "server", "https://nextjs.org/docs", keys="js:next", files=r"(^|/)next\.config\.\w+$"),
    _t("nuxt", "Nuxt", "framework", "server", "https://nuxt.com/docs/getting-started/introduction", keys="js:nuxt", files=r"(^|/)nuxt\.config\.\w+$"),
    _t("spring-boot", "Spring Boot", "framework", "server", "https://docs.spring.io/spring-boot/index.html", keys="jvm:org.springframework.boot"),
    _t("spring", "Spring", "framework", "server", "https://docs.spring.io/spring-framework/reference/overview.html", keys="jvm:org.springframework"),
    _t("aspnet", "ASP.NET Core", "framework", "server", "https://learn.microsoft.com/en-us/aspnet/core/overview", keys="net:microsoft.aspnetcore,microsoft.net.sdk.web"),
    _t("laravel", "Laravel", "framework", "server", "https://laravel.com/docs/master", keys="php:laravel,illuminate", files="(^|/)artisan$"),
    _t("symfony", "Symfony", "framework", "server", "https://symfony.com/what-is-symfony", keys="php:symfony"),
    _t("rails", "Ruby on Rails", "framework", "server", "https://guides.rubyonrails.org/getting_started.html", keys="rb:rails,railties,activerecord,actionpack"),
    _t("sinatra", "Sinatra", "framework", "server", "https://sinatrarb.com/", keys="rb:sinatra"),
    _t("gin", "Gin", "framework", "server", "https://gin-gonic.com/en/docs/introduction/", keys="go:github.com/gin-gonic/gin"),
    _t("echo", "Echo", "framework", "server", "https://echo.labstack.com/docs", keys="go:github.com/labstack/echo"),
    _t("fiber", "Fiber", "framework", "server", "https://docs.gofiber.io/", keys="go:github.com/gofiber/fiber"),
    _t("actix", "Actix Web", "framework", "server", "https://actix.rs/docs/whatis", keys="rs:actix-web,actix_web"),
    _t("axum", "Axum", "framework", "server", "https://docs.rs/axum/latest/axum/", keys="rs:axum"),
    _t("starlette", "Starlette", "framework", "server", "https://starlette.dev/", keys="py:starlette"),
    _t("aiohttp", "aiohttp", "framework", "server", "https://docs.aiohttp.org/en/stable/", keys="py:aiohttp"),
    _t("werkzeug", "Werkzeug", "library", "server", "https://werkzeug.palletsprojects.com/en/stable/", keys="py:werkzeug"),
    _t("uvicorn", "Uvicorn", "tool", "runner", "https://www.uvicorn.org/", keys="py:uvicorn"),
    _t("gunicorn", "Gunicorn", "tool", "runner", "https://gunicorn.org/", keys="py:gunicorn"),
    _t("react", "React", "library", "interface", "https://react.dev/", keys="js:react,react-dom"),
    _t("react-router", "React Router", "library", "interface", "https://reactrouter.com/home", keys="js:react-router,react-router-dom"),
    _t("vue", "Vue", "framework", "interface", "https://vuejs.org/guide/introduction.html", keys="js:vue,@vue"),
    _t("angular", "Angular", "framework", "interface", "https://angular.dev/overview", keys="js:@angular/core,@angular", files=r"(^|/)angular\.json$"),
    _t("svelte", "Svelte", "framework", "interface", "https://svelte.dev/docs/svelte/overview", keys="js:svelte,@sveltejs"),
    _t("jquery", "jQuery", "library", "interface", "https://jquery.com/", keys="js:jquery"),
    _t("react-native", "React Native", "framework", "interface", "https://reactnative.dev/docs/getting-started", keys="js:react-native"),
    _t("flutter", "Flutter", "framework", "interface", "https://docs.flutter.dev/resources/architectural-overview", keys="dart:flutter"),
    _t("electron", "Electron", "framework", "interface", "https://www.electronjs.org/docs/latest/", keys="js:electron"),
    _t("tailwind", "Tailwind CSS", "framework", "interface", "https://tailwindcss.com/docs/styling-with-utility-classes", keys="js:tailwindcss,@tailwindcss", files=r"(^|/)tailwind\.config\.\w+$"),
    _t("bootstrap", "Bootstrap", "framework", "interface", "https://getbootstrap.com/docs/5.3/getting-started/introduction/", keys="js:bootstrap rb:bootstrap jvm:org.webjars.npm:bootstrap,org.webjars:bootstrap"),
    _t("redux", "Redux", "library", "interface", "https://redux.js.org/introduction/getting-started", keys="js:redux,react-redux,@reduxjs/toolkit"),
    _t("zustand", "Zustand", "library", "interface", "https://github.com/pmndrs/zustand", keys="js:zustand"),
    _t("tanstack-query", "TanStack Query", "library", "interface", "https://tanstack.com/query/latest/docs/framework/react/overview", keys="js:@tanstack/react-query,react-query"),
    _t("jinja", "Jinja", "library", "template", "https://jinja.palletsprojects.com/en/stable/intro/", keys="py:jinja2"),
    _t("thymeleaf", "Thymeleaf", "library", "template", "https://www.thymeleaf.org/", keys="jvm:org.thymeleaf,org.springframework.boot:spring-boot-starter-thymeleaf"),
    _t("jekyll", "Jekyll", "tool", "template", "https://jekyllrb.com/docs/", keys="rb:jekyll,jekyll-theme"),
    _t("postgresql", "PostgreSQL", "database", "database", "https://www.postgresql.org/about/", keys="py:psycopg,psycopg2,psycopg2-binary,asyncpg js:pg,postgres,pg-promise go:github.com/lib/pq,github.com/jackc/pgx jvm:org.postgresql rs:tokio-postgres,postgres rb:pg net:npgsql", images="postgres postgis pgvector timescaledb"),
    _t("mysql", "MySQL", "database", "database", "https://dev.mysql.com/doc/refman/8.4/en/what-is-mysql.html", keys="py:mysqlclient,mysqldb,pymysql,mysql,mysql-connector-python,aiomysql js:mysql,mysql2 go:github.com/go-sql-driver/mysql jvm:com.mysql,mysql rb:mysql2 net:mysql.data,mysqlconnector", images="mysql"),
    _t("mariadb", "MariaDB", "database", "database", "https://mariadb.org/about/", keys="js:mariadb jvm:org.mariadb.jdbc py:mariadb", images="mariadb"),
    _t("sqlite", "SQLite", "database", "database", "https://www.sqlite.org/about.html", keys="py:sqlite3,aiosqlite,pysqlite3 js:sqlite3,better-sqlite3 go:github.com/mattn/go-sqlite3,modernc.org/sqlite jvm:org.xerial rs:rusqlite rb:sqlite3 net:microsoft.data.sqlite dart:sqflite"),
    _t("h2", "H2", "database", "database", "https://www.h2database.com/html/main.html", keys="jvm:com.h2database"),
    _t("sqlserver", "SQL Server", "database", "database", "https://learn.microsoft.com/en-us/sql/sql-server/what-is-sql-server", keys="net:microsoft.data.sqlclient,system.data.sqlclient,microsoft.entityframeworkcore.sqlserver jvm:com.microsoft.sqlserver js:mssql py:pyodbc,pymssql", images="mssql"),
    _t("mongodb", "MongoDB", "database", "database", "https://www.mongodb.com/docs/manual/introduction/", keys="py:pymongo,motor,mongoengine js:mongodb go:go.mongodb.org/mongo-driver jvm:org.mongodb net:mongodb.driver rb:mongo", images="mongo"),
    _t("redis", "Redis", "database", "cache", "https://redis.io/docs/latest/get-started/", keys="py:redis,aioredis,django-redis js:redis,ioredis go:github.com/redis/go-redis,github.com/go-redis/redis jvm:org.springframework.data.redis,redis.clients.jedis,io.lettuce rs:redis rb:redis php:predis net:stackexchange.redis", images="redis valkey"),
    _t("memcached", "Memcached", "database", "cache", "https://memcached.org/about", keys="py:pymemcache,python-memcached,pylibmc js:memcached,memjs go:github.com/bradfitz/gomemcache rb:dalli", images="memcached"),
    _t("elasticsearch", "Elasticsearch", "database", "search", "https://www.elastic.co/docs/solutions/search/get-started", keys="py:elasticsearch,opensearch-py js:@elastic/elasticsearch go:github.com/elastic/go-elasticsearch jvm:org.elasticsearch,co.elastic.clients", images="elasticsearch opensearch"),
    _t("sqlalchemy", "SQLAlchemy", "library", "orm", "https://www.sqlalchemy.org/", keys="py:sqlalchemy,flask-sqlalchemy,sqlmodel"),
    _t("alembic", "Alembic", "tool", "migration", "https://alembic.sqlalchemy.org/en/latest/", keys="py:alembic", files=r"(^|/)alembic\.ini$"),
    _t("prisma", "Prisma", "library", "orm", "https://www.prisma.io/docs/orm/overview/introduction/what-is-prisma", keys="js:prisma,@prisma/client", files=r"\.prisma$"),
    _t("typeorm", "TypeORM", "library", "orm", "https://typeorm.io/docs/getting-started/", keys="js:typeorm"),
    _t("sequelize", "Sequelize", "library", "orm", "https://sequelize.org/", keys="js:sequelize"),
    _t("mongoose", "Mongoose", "library", "orm", "https://mongoosejs.com/docs/index.html", keys="js:mongoose"),
    _t("drizzle", "Drizzle", "library", "orm", "https://orm.drizzle.team/docs/overview", keys="js:drizzle-orm,drizzle-kit"),
    _t("hibernate", "Hibernate and JPA", "library", "orm", "https://hibernate.org/orm/", keys="jvm:org.hibernate,jakarta.persistence,javax.persistence"),
    _t("spring-data", "Spring Data", "library", "orm", "https://spring.io/projects/spring-data", keys="jvm:org.springframework.data,org.springframework.boot:spring-boot-starter-data-jpa"),
    _t("entity-framework", "Entity Framework Core", "library", "orm", "https://learn.microsoft.com/en-us/ef/core/", keys="net:microsoft.entityframeworkcore"),
    _t("gorm", "GORM", "library", "orm", "https://gorm.io/docs/", keys="go:gorm.io,github.com/jinzhu/gorm"),
    _t("sqlx", "sqlx", "library", "orm", "https://docs.rs/sqlx/latest/sqlx/", keys="go:github.com/jmoiron/sqlx rs:sqlx"),
    _t("diesel", "Diesel", "library", "orm", "https://diesel.rs/", keys="rs:diesel", files=r"(^|/)diesel\.toml$"),
    _t("flyway", "Flyway", "tool", "migration", "https://documentation.red-gate.com/fd", keys="jvm:org.flywaydb"),
    _t("doctrine", "Doctrine", "library", "orm", "https://www.doctrine-project.org/projects/doctrine-orm/en/current/tutorials/getting-started.html", keys="php:doctrine"),
    _t("celery", "Celery", "framework", "queue", "https://docs.celeryq.dev/en/stable/getting-started/introduction.html", keys="py:celery,django-celery-beat"),
    _t("rabbitmq", "RabbitMQ", "service", "queue", "https://www.rabbitmq.com/tutorials/tutorial-one-python", keys="py:pika,aio-pika,kombu js:amqplib go:github.com/rabbitmq/amqp091-go,github.com/streadway/amqp jvm:org.springframework.amqp,com.rabbitmq net:rabbitmq.client", images="rabbitmq"),
    _t("kafka", "Apache Kafka", "service", "queue", "https://kafka.apache.org/intro", keys="py:kafka-python,kafka,confluent-kafka,confluent_kafka,aiokafka js:kafkajs go:github.com/segmentio/kafka-go,github.com/ibm/sarama jvm:org.apache.kafka,org.springframework.kafka net:confluent.kafka rs:rdkafka", images="kafka redpanda"),
    _t("nats", "NATS", "service", "queue", "https://docs.nats.io/nats-concepts/what-is-nats", keys="py:nats-py,nats js:nats go:github.com/nats-io/nats.go", images="nats"),
    _t("bullmq", "Bull and BullMQ", "library", "queue", "https://docs.bullmq.io/", keys="js:bull,bullmq,@nestjs/bull,@nestjs/bullmq"),
    _t("sidekiq", "Sidekiq", "framework", "queue", "https://sidekiq.org/", keys="rb:sidekiq"),
    _t("rq", "RQ", "library", "queue", "https://python-rq.org/", keys="py:rq,django-rq"),
    _t("pytest", "pytest", "tool", "test", "https://docs.pytest.org/en/stable/", keys="py:pytest"),
    _t("jest", "Jest", "tool", "test", "https://jestjs.io/", keys="js:jest,@jest/globals,ts-jest", files=r"(^|/)jest\.config\.\w+$"),
    _t("vitest", "Vitest", "tool", "test", "https://vitest.dev/guide/", keys="js:vitest"),
    _t("mocha", "Mocha", "tool", "test", "https://mochajs.org/", keys="js:mocha", files=r"(^|/)\.mocharc(\.\w+)?$"),
    _t("supertest", "SuperTest", "library", "test", "https://github.com/ladjs/supertest", keys="js:supertest"),
    _t("junit", "JUnit", "tool", "test", "https://docs.junit.org/current/user-guide/", keys="jvm:org.junit,junit"),
    _t("mockito", "Mockito", "library", "test", "https://site.mockito.org/", keys="jvm:org.mockito"),
    _t("phpunit", "PHPUnit", "tool", "test", "https://phpunit.de/index.html", keys="php:phpunit", files=r"(^|/)phpunit\.xml(\.dist)?$"),
    _t("rspec", "RSpec", "tool", "test", "https://rspec.info/", keys="rb:rspec,rspec-rails"),
    _t("testify", "Testify", "library", "test", "https://github.com/stretchr/testify", keys="go:github.com/stretchr/testify"),
    _t("playwright", "Playwright", "tool", "test", "https://playwright.dev/docs/intro", keys="js:playwright,@playwright/test py:playwright,pytest-playwright", files=r"(^|/)playwright\.config\.\w+$"),
    _t("cypress", "Cypress", "tool", "test", "https://docs.cypress.io/app/get-started/why-cypress", keys="js:cypress", files=r"(^|/)cypress\.config\.\w+$"),
    _t("selenium", "Selenium", "tool", "test", "https://www.selenium.dev/documentation/overview/", keys="py:selenium jvm:org.seleniumhq.selenium,org.openqa.selenium js:selenium-webdriver", images="selenium"),
    _t("testcontainers", "Testcontainers", "library", "test", "https://testcontainers.com/getting-started/", keys="jvm:org.testcontainers py:testcontainers js:testcontainers,@testcontainers go:github.com/testcontainers/testcontainers-go"),
    _t("npm", "npm", "tool", "build", "https://docs.npmjs.com/about-npm", files=r"(^|/)package\.json$"),
    _t("vite", "Vite", "tool", "build", "https://vite.dev/guide/", keys="js:vite", files=r"(^|/)vite\.config\.\w+$"),
    _t("webpack", "webpack", "tool", "build", "https://webpack.js.org/concepts/", keys="js:webpack", files=r"(^|/)webpack\.[\w.]*\.?js$|(^|/)webpack\.config\.\w+$"),
    _t("esbuild", "esbuild", "tool", "build", "https://esbuild.github.io/", keys="js:esbuild"),
    _t("rollup", "Rollup", "tool", "build", "https://rollupjs.org/introduction/", keys="js:rollup,@rollup", files=r"(^|/)rollup\.config\.\w+$"),
    _t("babel", "Babel", "tool", "build", "https://babeljs.io/docs/", keys="js:@babel/core,@babel,babel-core", files=r"(^|/)(babel\.config\.\w+|\.babelrc(\.\w+)?)$"),
    _t("eslint", "ESLint", "tool", "quality", "https://eslint.org/docs/latest/use/getting-started", keys="js:eslint", files=r"(^|/)(\.eslintrc(\.\w+)?|eslint\.config\.\w+)$"),
    _t("prettier", "Prettier", "tool", "quality", "https://prettier.io/docs/", keys="js:prettier", files=r"(^|/)(\.prettierrc(\.\w+)?|prettier\.config\.\w+)$"),
    _t("ruff", "Ruff", "tool", "quality", "https://docs.astral.sh/ruff/", keys="py:ruff", files=r"(^|/)\.?ruff\.toml$"),
    _t("mypy", "mypy", "tool", "quality", "https://mypy.readthedocs.io/en/stable/", keys="py:mypy", files=r"(^|/)\.?mypy\.ini$"),
    _t("tox", "tox", "tool", "build", "https://tox.wiki/en/latest/", keys="py:tox", files=r"(^|/)tox\.ini$"),
    _t("setuptools", "setuptools", "tool", "build", "https://setuptools.pypa.io/en/latest/", keys="py:setuptools", files=r"(^|/)setup\.(py|cfg)$"),
    _t("poetry", "Poetry", "tool", "build", "https://python-poetry.org/docs/", files=r"(^|/)poetry\.lock$"),
    _t("uv", "uv", "tool", "build", "https://docs.astral.sh/uv/", files=r"(^|/)uv\.lock$"),
    _t("maven", "Maven", "tool", "build", "https://maven.apache.org/what-is-maven.html", files=r"(^|/)pom\.xml$"),
    _t("gradle", "Gradle", "tool", "build", "https://docs.gradle.org/current/userguide/userguide.html", files=r"(^|/)(build|settings)\.gradle(\.kts)?$"),
    _t("cargo", "Cargo", "tool", "build", "https://doc.rust-lang.org/cargo/", files=r"(^|/)Cargo\.toml$"),
    _t("go-modules", "Go modules", "tool", "build", "https://go.dev/ref/mod", files=r"(^|/)go\.mod$"),
    _t("composer", "Composer", "tool", "build", "https://getcomposer.org/doc/00-intro.md", files=r"(^|/)composer\.json$"),
    _t("bundler", "Bundler", "tool", "build", "https://bundler.io/", files="(^|/)Gemfile$"),
    _t("make", "Make", "tool", "build", "https://www.gnu.org/software/make/", files="(^|/)(GNU)?[Mm]akefile$"),
    _t("github-actions", "GitHub Actions", "platform", "ci", "https://docs.github.com/en/actions/get-started/understand-github-actions", files=r"(^|/)\.github/workflows/[^/]+\.ya?ml$"),
    _t("gitlab-ci", "GitLab CI", "platform", "ci", "https://docs.gitlab.com/ci/", files=r"(^|/)\.gitlab-ci\.ya?ml$"),
    _t("docker", "Docker", "tool", "container", "https://docs.docker.com/get-started/docker-overview/", files=r"(^|/)(Dockerfile|Containerfile)(\.[\w-]+)?$|\.dockerfile$"),
    _t("docker-compose", "Docker Compose", "tool", "container", "https://docs.docker.com/compose/", files=r"(^|/)(docker-)?compose(\.[\w-]+)?\.ya?ml$"),
    _t("kubernetes", "Kubernetes", "platform", "container", "https://kubernetes.io/docs/concepts/overview/", keys="go:k8s.io py:kubernetes js:@kubernetes/client-node"),
    _t("helm", "Helm", "tool", "container", "https://helm.sh/docs/intro/introduction/", files=r"(^|/)Chart\.yaml$"),
    _t("terraform", "Terraform", "tool", "infrastructure", "https://developer.hashicorp.com/terraform/intro", files=r"\.tf$"),
    _t("nginx", "nginx", "service", "web server", "https://nginx.org/en/", images="nginx", files=r"(^|/)nginx[\w.-]*\.conf$"),
    _t("prometheus", "Prometheus", "service", "monitoring", "https://prometheus.io/docs/introduction/overview/", keys="py:prometheus-client,prometheus_client js:prom-client go:github.com/prometheus/client_golang jvm:io.micrometer rs:prometheus", images="prometheus"),
    _t("grafana", "Grafana", "service", "monitoring", "https://grafana.com/docs/grafana/latest/introduction/", images="grafana"),
    _t("opentelemetry", "OpenTelemetry", "library", "monitoring", "https://opentelemetry.io/docs/what-is-opentelemetry/", keys="py:opentelemetry-api,opentelemetry-sdk,opentelemetry js:@opentelemetry go:go.opentelemetry.io jvm:io.opentelemetry"),
    _t("sentry", "Sentry", "service", "monitoring", "https://docs.sentry.io/product/", keys="py:sentry-sdk,sentry_sdk js:@sentry go:github.com/getsentry/sentry-go jvm:io.sentry rb:sentry-ruby,sentry-rails php:sentry"),
    _t("aws", "Amazon Web Services", "platform", "cloud", "https://docs.aws.amazon.com/whitepapers/latest/aws-overview/what-is-cloud-computing.html", keys="py:boto3,botocore,aioboto3 js:aws-sdk,@aws-sdk go:github.com/aws/aws-sdk-go,github.com/aws/aws-sdk-go-v2 jvm:software.amazon.awssdk,com.amazonaws rb:aws-sdk,aws-sdk-s3 php:aws net:awssdk rs:aws-sdk-s3,aws-config"),
    _t("google-cloud", "Google Cloud", "platform", "cloud", "https://cloud.google.com/docs/overview", keys="py:google.cloud,google-cloud-storage,google-cloud-bigquery,google-cloud-pubsub js:@google-cloud go:cloud.google.com/go jvm:com.google.cloud"),
    _t("azure", "Microsoft Azure", "platform", "cloud", "https://azure.microsoft.com/en-us/resources/cloud-computing-dictionary/what-is-azure/", keys="py:azure,azure-identity,azure-storage-blob js:@azure go:github.com/azure/azure-sdk-for-go jvm:com.azure net:azure"),
    _t("firebase", "Firebase", "platform", "cloud", "https://firebase.google.com/docs", keys="py:firebase-admin,firebase_admin js:firebase,firebase-admin jvm:com.google.firebase dart:firebase_core"),
    _t("supabase", "Supabase", "platform", "cloud", "https://supabase.com/docs/guides/getting-started", keys="js:@supabase py:supabase dart:supabase_flutter"),
    _t("stripe", "Stripe", "service", "payment", "https://docs.stripe.com/payments", keys="py:stripe js:stripe,@stripe go:github.com/stripe/stripe-go jvm:com.stripe rb:stripe php:stripe net:stripe.net"),
    _t("sendgrid", "SendGrid", "service", "mail", "https://www.twilio.com/docs/sendgrid", keys="py:sendgrid js:@sendgrid go:github.com/sendgrid/sendgrid-go jvm:com.sendgrid"),
    _t("twilio", "Twilio", "service", "message", "https://www.twilio.com/docs/usage/api", keys="py:twilio js:twilio jvm:com.twilio.sdk"),
    _t("openai", "OpenAI API", "service", "language model", "https://github.com/openai/openai-python", keys="py:openai js:openai"),
    _t("nodemailer", "Nodemailer", "library", "mail", "https://nodemailer.com/", keys="js:nodemailer"),
    _t("requests", "Requests", "library", "client", "https://requests.readthedocs.io/en/latest/", keys="py:requests"),
    _t("httpx", "HTTPX", "library", "client", "https://www.python-httpx.org/", keys="py:httpx"),
    _t("axios", "axios", "library", "client", "https://axios-http.com/docs/intro", keys="js:axios"),
    _t("graphql", "GraphQL", "library", "api", "https://graphql.org/learn/", keys="js:graphql,@apollo/server,@apollo/client,apollo-server py:graphene,strawberry-graphql,graphql-core go:github.com/99designs/gqlgen,github.com/graphql-go/graphql jvm:com.graphql-java rb:graphql", files=r"\.(graphql|gql)$"),
    _t("grpc", "gRPC", "library", "api", "https://grpc.io/docs/what-is-grpc/introduction/", keys="py:grpcio js:@grpc/grpc-js go:google.golang.org/grpc jvm:io.grpc rs:tonic net:grpc"),
    _t("protobuf", "Protocol Buffers", "library", "format", "https://protobuf.dev/overview/", keys="py:protobuf js:protobufjs,google-protobuf go:google.golang.org/protobuf,github.com/golang/protobuf jvm:com.google.protobuf rs:prost", files=r"\.proto$"),
    _t("socketio", "Socket.IO", "library", "api", "https://socket.io/docs/v4/", keys="js:socket.io,socket.io-client py:python-socketio,flask-socketio"),
    _t("jwt", "JSON Web Tokens", "library", "auth", "https://www.jwt.io/introduction", keys="py:pyjwt,python-jose,jose,jwt js:jsonwebtoken,jose go:github.com/golang-jwt/jwt,github.com/dgrijalva/jwt-go jvm:io.jsonwebtoken,com.auth0 rb:jwt php:firebase/php-jwt,tymon/jwt-auth rs:jsonwebtoken net:system.identitymodel.tokens.jwt"),
    _t("passport", "Passport", "library", "auth", "https://www.passportjs.org/docs/", keys="js:passport,@nestjs/passport"),
    _t("spring-security", "Spring Security", "framework", "auth", "https://docs.spring.io/spring-security/reference/index.html", keys="jvm:org.springframework.security,org.springframework.boot:spring-boot-starter-security"),
    _t("bcrypt", "bcrypt", "library", "auth", "https://github.com/pyca/bcrypt", keys="py:bcrypt js:bcrypt,bcryptjs go:golang.org/x/crypto/bcrypt rb:bcrypt rs:bcrypt"),
    _t("cryptography", "cryptography", "library", "auth", "https://cryptography.io/en/latest/", keys="py:cryptography"),
    _t("pydantic", "Pydantic", "library", "validation", "https://docs.pydantic.dev/latest/", keys="py:pydantic,pydantic-settings"),
    _t("zod", "Zod", "library", "validation", "https://zod.dev/", keys="js:zod"),
    _t("numpy", "NumPy", "library", "numbers", "https://numpy.org/doc/stable/user/whatisnumpy.html", keys="py:numpy"),
    _t("pandas", "pandas", "library", "numbers", "https://pandas.pydata.org/docs/getting_started/overview.html", keys="py:pandas"),
    _t("pytorch", "PyTorch", "library", "machine learning", "https://pytorch.org/docs/stable/index.html", keys="py:torch"),
    _t("tensorflow", "TensorFlow", "library", "machine learning", "https://www.tensorflow.org/overview", keys="py:tensorflow,keras"),
    _t("scikit-learn", "scikit-learn", "library", "machine learning", "https://scikit-learn.org/stable/getting_started.html", keys="py:scikit-learn,sklearn"),
    _t("click", "Click", "library", "cli", "https://click.palletsprojects.com/en/stable/", keys="py:click"),
    _t("typer", "Typer", "library", "cli", "https://typer.tiangolo.com/", keys="py:typer"),
    _t("clap", "clap", "library", "cli", "https://docs.rs/clap/latest/clap/", keys="rs:clap"),
    _t("cobra", "Cobra", "library", "cli", "https://cobra.dev/", keys="go:github.com/spf13/cobra"),
    _t("serde", "Serde", "library", "format", "https://serde.rs/", keys="rs:serde,serde_json,serde_derive"),
    _t("tokio", "Tokio", "library", "runtime", "https://tokio.rs/tokio/tutorial", keys="rs:tokio"),
    _t("lodash", "Lodash", "library", "helper", "https://lodash.com/", keys="js:lodash,lodash-es"),
    _t("lombok", "Lombok", "library", "helper", "https://projectlombok.org/", keys="jvm:org.projectlombok,lombok"),
    _t("jackson", "Jackson", "library", "format", "https://github.com/FasterXML/jackson", keys="jvm:com.fasterxml.jackson,tools.jackson"),
    _t("react-hook-form", "React Hook Form", "library", "interface", "https://react-hook-form.com/get-started", keys="js:react-hook-form"),
]

TECHNOLOGIES: dict[str, Technology] = {t.id: t for t in _ENTRIES}
OF_LANGUAGE = {x: x for x in TECHNOLOGIES} | {"jsx": "javascript", "tsx": "typescript"}  # language of a file -> entry
# The first part of a connection string -> entry
SCHEMES = {"postgres": "postgresql", "postgresql": "postgresql", "mysql": "mysql", "mariadb": "mariadb", "sqlite": "sqlite", "mongodb": "mongodb", "mongodb+srv": "mongodb", "redis": "redis", "rediss": "redis", "amqp": "rabbitmq", "amqps": "rabbitmq",
           "h2": "h2", "sqlserver": "sqlserver", "mssql": "sqlserver", "kafka": "kafka", "nats": "nats"}
ECOSYSTEM = {"python": "py", "javascript": "js", "jsx": "js", "typescript": "js", "tsx": "js", "vue": "js", "svelte": "js", "astro": "js", "java": "jvm", "kotlin": "jvm", "scala": "jvm", "go": "go", "rust": "rs", "ruby": "rb", "php": "php", "csharp": "net", "dart": "dart", "elixir": "hex", "swift": "swift"}


def _index() -> dict[tuple[str, str], str]:
    return {name: t.id for t in TECHNOLOGIES.values() for name in t.names}


_BY_NAME = _index()


_FORMAT_ONLY = re.compile(r"mongo-driver(/v\d+)?/bson")  # the format of MongoDB without its database


def _normal(eco: str, name: str) -> str:
    name = name.strip().lower()
    if eco == "php":
        name = name.replace("\\", "/")
    if eco == "rs":
        name = name.replace("::", ".")
    return name


@lru_cache(maxsize=50_000)
def by_package(eco: str, name: str) -> Technology | None:
    """The technology that a package or an import belongs to. The longest known name that it starts with decides."""
    name = _normal(eco, name)
    if _FORMAT_ONLY.search(name):
        return None
    for end in range(len(name), 0, -1):
        if end == len(name) or name[end] in "/.:":
            hit = _BY_NAME.get((eco, name[:end])) or (_BY_NAME.get((eco, name[:end].replace("_", "-"))) if eco in ("py", "rs") else None)
            if hit:
                return TECHNOLOGIES[hit]
    return None


@lru_cache(maxsize=2000)
def by_image(image: str) -> Technology | None:
    """The technology in a container image: ``docker.io/library/postgres:16-alpine`` is PostgreSQL."""
    name = image.strip().lower().split("@")[0]
    name = name.rsplit("/", 1)[-1].split(":")[0]
    return next((t for t in TECHNOLOGIES.values() if name in t.images.split()), None)


_FILES = [(t.id, re.compile(t.files)) for t in TECHNOLOGIES.values() if t.files]


def by_file(path: str) -> list[Technology]:
    """Technologies that a file belongs to by its name, such as a Dockerfile."""
    return [TECHNOLOGIES[i] for i, rx in _FILES if rx.search(path)]


_SCHEME = re.compile(r"(?<![\w.])(?:jdbc:)?(postgres(?:ql)?|mysql|mariadb|sqlite|mongodb(?:\+srv)?|rediss?|amqps?|h2|sqlserver|mssql|nats)(?:\+\w+)?:(?=//|mem:|file:|tcp:)", re.I)


def in_address(line: str) -> str:
    """The id of the database that a connection string on a line names. Empty when there is none."""
    m = _SCHEME.search(line)
    return SCHEMES[m[1].lower()] if m else ""


def told(t: Technology, level: str) -> dict:
    """What is generally known about a technology, for one level. Each level answers other questions."""
    terms = [{"term": a, "text": b} for a, b in t.concepts]
    if level == "beginner":
        return {"what": t.plain, "analogy": t.analogy, "why": t.why, "without": t.without, "concepts": terms}
    if level == "learner":
        return {"what": f"{t.plain} In technical words: {t.exact[:1].lower() + t.exact[1:] if t.exact[1:2].islower() or t.exact[1:2] == ' ' else t.exact}", "analogy": t.analogy, "why": t.why, "without": t.without, "concepts": terms}
    if level == "intermediate":
        return {"what": t.exact, "analogy": "", "why": t.why, "without": t.without, "concepts": [*terms[:2], {"term": "Worth knowing", "text": t.limits}]}
    rows = [{"term": "Guarantees and limits", "text": t.limits}, {"term": "How it usually fails", "text": t.fails}]
    if level == "advanced":
        return {"what": t.exact, "analogy": "", "why": t.why, "without": "", "concepts": rows}
    return {"what": t.exact, "analogy": "", "why": "", "without": "", "concepts": rows[::-1]}


__all__ = ["ECOSYSTEM", "LEVELS", "OF_LANGUAGE", "SCHEMES", "TECHNOLOGIES", "Technology", "by_file", "by_image", "by_package", "in_address", "told"]
