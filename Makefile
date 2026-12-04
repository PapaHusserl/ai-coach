# Проверки качества. Всё через uv; qlty — внешний бинарник (curl -fsSL https://qlty.sh | sh).
QLTY ?= $(shell command -v qlty 2>/dev/null || echo $(HOME)/.qlty/bin/qlty)
SMELLS_MAX ?= 0
# Число воркеров mutmut.
JOBS ?= 4
# Модули для мутаций: по умолчанию изменённые относительно HEAD, иначе весь пакет.
MOD ?= $(or $(shell git diff --name-only HEAD -- src/ai_coach | grep '\.py$$' | sed -e 's|^src/||' -e 's|/__init__\.py$$||' -e 's|\.py$$||' -e 's|/|.|g' -e 's|$$|.*|'),ai_coach.*)

.PHONY: check lint fmt types smells dead cov personal player-test mutate mutate-one mutate-report install-trener

check: lint types smells dead cov personal player-test
	@echo "check: OK"

lint:
	uv run ruff check
	uv run ruff format --check

fmt:
	uv run ruff format
	uv run ruff check --fix

types:
	uv run pyright

smells:
	@n=$$($(QLTY) smells --all --no-snippets 2>/dev/null | grep -cE '^ +[0-9]+  ' || true); \
	echo "smells: $$n (max $(SMELLS_MAX))"; \
	if [ $$n -gt $(SMELLS_MAX) ]; then $(QLTY) smells --all; exit 1; fi

dead:
	uv run vulture

cov:
	uv run pytest --cov

# Личные значения в отслеживаемых файлах: сверка с живой базой (только чтение); базы нет — «пропуск», код 0.
personal:
	@uv run python spikes/privacy/scan.py

# JS-тесты плеера (нужен node >= 18).
player-test:
	@command -v node >/dev/null 2>&1 || { echo "player-test: не найден node — установите Node.js (brew install node)"; exit 1; }
	node --test "tests/player/*.test.mjs" "tests/web/*.test.mjs"

# Мутации: запускать фоном вне агента. Отчёт — reports/mutmut.txt. Связку «функция -> тесты» mutmut собирает заново
# на каждый запуск (rm stats). Шаблон имён — `модуль.x_функция*`, не `…__mutmut_*`. Несколько шаблонов — через
# пробел в MOD: каждое слово уходит отдельным именем, связка собирается один раз.
mutate:
	@mkdir -p reports
	@echo "mutmut: $(MOD) -> reports/mutmut.log, отчёт reports/mutmut.txt"
	nohup sh -c 'rm -f mutants/mutmut-stats.json; uv run mutmut run $(foreach m,$(MOD),"$(m)") --max-children $(JOBS) > reports/mutmut.log 2>&1; $(MAKE) mutate-report' >/dev/null 2>&1 &

# Ручной прогон одного мутанта по его тестам (снятие timeout): убит — только код 1 pytest (красный), код 0 — выживший,
# код 2 и выше — не вердикт. NAME — полное имя мутанта из reports/mutmut.txt, например ai_coach.kp.x_fetch_kp__mutmut_1.
# Пустой NAME, нет связки или пустой список тестов — отказ с кодом 3, pytest не запускается.
mutate-one:
	@test -n "$(NAME)" || { echo "mutate-one: нужен NAME=<мутант>"; exit 3; }; \
	out=$$(uv run mutmut tests-for-mutant "$(NAME)") || { echo "mutate-one: tests-for-mutant не отработал: $$out"; exit 3; }; \
	files=$$(printf '%s\n' "$$out" | sed 's/::.*//' | sort -u | grep .); \
	test -n "$$files" || { echo "mutate-one: для $(NAME) нет тестов"; exit 3; }; \
	cd mutants && MUTANT_UNDER_TEST="$(NAME)" PYTHONPATH=src ../.venv/bin/python -m pytest $$files -x -q -p no:cacheprovider

mutate-report:
	@mkdir -p reports
	uv run mutmut results --all true > reports/mutmut.txt 2>&1 || true
	@echo "отчёт: reports/mutmut.txt"; awk -F': ' 'NF==2{c[$$2]++} END{for(k in c) printf "  %s: %d\n", k, c[k]}' reports/mutmut.txt

# Команда `тренер` в любой папке: symlink в ~/.local/bin.
install-trener:
	mkdir -p $(HOME)/.local/bin
	ln -sf $(CURDIR)/bin/trener $(HOME)/.local/bin/тренер
