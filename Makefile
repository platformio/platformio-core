lint:
	uv run pylint --rcfile=./.pylintrc ./tests
	uv run pylint --rcfile=./.pylintrc ./platformio

isort:
	uv run isort ./platformio
	uv run isort ./tests

format:
	uv run black ./platformio
	uv run black ./tests

codespell:
	uv run codespell --skip "./build,./docs/_build,./uv.lock" -L "AtLeast,TRE,ans,dout,homestate,ser"

test:
	uv run pytest --verbose -m "not integration" -n auto --dist=loadscope tests --ignore tests/test_examples.py

test-integration:
	uv run pytest --verbose -n 6 --dist=loadscope tests --ignore tests/test_examples.py

testexamples:
	uv run python scripts/install_devplatforms.py
	uv run pytest --verbose tests/test_examples.py

before-commit: codespell isort format lint

clean-docs:
	rm -rf docs/_build

clean: clean-docs
	find . -name \*.pyc -delete
	find . -name __pycache__ -delete
	rm -rf .cache
	rm -rf build
	rm -rf dist
	rm -rf htmlcov
	rm -f .coverage

profile:
	# Usage $ > make PIOARGS="boards" profile
	mkdir -p .cache
	uv run python -m cProfile -o .cache/cprofile.prof -m platformio ${PIOARGS}
	uv run --with snakeviz snakeviz .cache/cprofile.prof

pack:
	uv build
