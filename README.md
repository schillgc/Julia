# Project Portfolio

A collection of application, artificial-intelligence, data-analysis, and machine-learning projects. The repository currently contains Python projects under the `Python/` directory.

Created by [Gavin Schilling](https://about.me/gavinschilling).

## Application projects

| Project | Description / location |
|---|---|
| [Academic Scheduling](Python/Frameworks/Django/Hayden) | Django-based academic scheduling project |
| [Age Calculator](Python/Console%20Apps/Utilities/Age%20Calculator) | Console utility |
| [Career System](Python/Frameworks/Django/Hires) | Django-based career system |
| [Phone Tracker](Python/Console%20Apps/Utilities/Phone%20Tracker) | Console utility |

## Artificial intelligence

- [Degrees of Separation](Python/Console%20Apps/Utilities/Kevin%20Bacon%206-Degrees%20AI)
- [AI Maze](Python/Frameworks/PyGame/AI%20Maze)
- [Tic-Tac-Toe AI](Python/Frameworks/PyGame/Tic-Tac-Toe%20AI/tictactoe)

## Data analysis and notebooks

- [COVID-19 analysis](Python/Frameworks/Notebooks/Jupyter%20Notebooks/Corona%20Virus/CoronaVirus.ipynb)
- [Louisville Metro Government: Hours Not Worked](Python/Frameworks/Notebooks/Jupyter%20Notebooks/Louisville%20Metro%20Government/HoursNotWorked.ipynb)
- [March for Our Lives](Python/Frameworks/Notebooks/Jupyter%20Notebooks/March%20for%20Our%20Lives/MassShootings.ipynb)
- [Bird Scooters](Python/Frameworks/Notebooks/Jupyter%20Notebooks/Bird%20Scooter/BirdScooter.ipynb)

## Working with the projects

Each project may have its own dependencies and run instructions. Check the project directory for its `README`, dependency manifest, and entry point before installing packages or running it. Avoid installing dependencies globally; use a project-specific virtual environment where applicable. Several legacy Django examples are SQLite-only local prototypes and deliberately refuse startup with `DEBUG=false`; they are not production deployment targets until a managed database backend and deployment controls have been added and tested.

For Jupyter notebooks, install Jupyter in the relevant environment and open the notebook from its project directory.

## Repository structure

- `Python/Console Apps/` — command-line applications and utilities
- `Python/Frameworks/` — framework-based applications and notebooks

The repository name is retained for compatibility with existing links and history.


## Security and local configuration

Review [SECURITY.md](SECURITY.md) before running any application or configuring integrations. Copy [.env.example](.env.example) into an ignored local `.env` file and set only the variables required by the project you are using. Never commit real credentials or personal financial/job-analysis inputs.
