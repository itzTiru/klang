"""Klang CLI entry point."""

from __future__ import annotations

import click

from klang import __version__


@click.group(help="Bit-perfect audio for Linux, in three clicks.")
@click.version_option(__version__, prog_name="klang")
def cli() -> None:
    pass


@cli.command()
def detect() -> None:
    """List playback-capable sound cards and their capabilities."""
    click.echo("Detection not yet implemented.")


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
