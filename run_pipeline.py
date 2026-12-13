from generate_script import generate_plan
from render_video import render_short
from upload_youtube import upload_video


def main() -> None:
    generate_plan()
    render_short()
    upload_video()


if __name__ == "__main__":
    main()
