import pytest

from lo9i.core.tools.bash_guard import find_danger


def _reason(command: str) -> str | None:
    danger = find_danger(command)
    return danger.reason if danger else None


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf /tmp/ae",
        "rm -rf /tmp/ae/ /private/tmp/b /var/tmp/c",
        "rm -rf /tmp/ae 2>/dev/null",
        "rm -rf /tmp/ae > /dev/null 2>&1 && ls",
        "rm -rf /tmp/ae &>/dev/null",
        "rm -rf /tmp/ae # the old build",
        "rm -rf /tmp/ae \\\n  /tmp/b",
        "rm -rf /tmp/ae/* /tmp/shot-*.png",
        "rm --recursive -- '/tmp/ae'",
        "rm -rf /var/folders/ab/c1_d2/T/tmp.x1",
        "rm -rf /private/var/folders/ab/c1_d2/T/tmp.x1",
        'rm -rf "$TMPDIR/ae"',
        "rm -rf ${TMPDIR}/ae ${TMPDIR:-/tmp}/b",
        'bash -c "rm -rf /tmp/ae"',
        "rm -f /tmp/ae.txt",
        "rm /Users/ana/projects/app/notes.txt",
        "rm -f ~/projects/app/a.log $HOME/projects/app/b.log",
        "rm notes.txt",
        "docker run --rm -v /etc/app:/etc/app image",
    ],
)
def test_temporary_folders_and_single_files_of_the_users_pass(command):
    assert _reason(command) is None


@pytest.mark.parametrize(
    "command",
    [
        *(f"rm -rf {path}" for path in ("/", "/*", "//", "/.", "/etc", "/etc/", "/etc/*", "/usr", "/bin", "/System")),
        *(f"rm -rf {path}" for path in ("/Users", "/home", "/var", "/Library", "/opt", "/private", "/private/etc")),
        *(f"rm -rf {path}" for path in ("/private/var", "/tmp", "/tmp/*", "/private/tmp", "/var/folders", "/ETC")),
        *(
            f"rm -rf {path}"
            for path in ("/Users/ana", "/Users/ana/*", "~", "~/", "$HOME", '"$HOME"/*', "/Volumes/Disk")
        ),
        "rm -rf /tmp/../etc",
        "rm -rf /tmp/ae /etc",
        "rm -rf /tmp/ae \\\n  /etc",
        "rm -rf /tmp/ae 2>/dev/null /etc",
        "rm -rf /tmp/ae; rm -rf /usr",
        "rm -rf /{etc,usr}",
        "bash -c 'rm -rf /etc'",
        "rm -rf '/etc'",
        "/bin/rm -rf /etc",
        "rm /etc/passwd",
        "rm -f /usr/local/bin/tool",
    ],
)
def test_the_root_and_the_systems_folders_are_flagged(command):
    assert _reason(command) == "delete in root path"


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf build",
        "rm -f -r build",
        "rm build -rf",
        "rm -{r,f} build",
        "rm --recursive build",
        "rm -R /Users/ana/projects/app/build",
        "rm -rf ~/projects/app",
        "rm -rf /tmp/ae build",
        "rm -rf /tmp/ae/$NAME",
        "rm -rf /tmp/$(cat name)",
        "rm -rf /tmp/ae <(true) build",
        "rm -rf /tmp/.*/etc",
        "rm -rf /tmp/{.,x}./etc",
        "TMPDIR=/ ; rm -rf $TMPDIR/etc",
        "unset TMPDIR; rm -rf ${TMPDIR}/etc; echo TMPDIR",
        "ssh host 'rm -rf $TMPDIR/etc'",
        'rm -rf "$DIR"',
        "ls | xargs rm -rf",
    ],
)
def test_deleting_recursively_anything_else_is_flagged(command):
    assert _reason(command) == "recursive delete"
