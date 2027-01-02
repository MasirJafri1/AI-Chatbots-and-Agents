import argparse

def non_empty_topic(value):
    topic = value.strip()
    if not topic:
        raise argparse.ArgumentTypeError("topic cannot be empty")
    return topic

def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Research a topic and write a news article about it."
    )
    parser.add_argument(
        "--topic",
        required=True,
        type=non_empty_topic,
        help='topic to research, e.g. "Latest developments in renewable energy"',
    )
    return parser.parse_args(argv)


def build_crew():
    # Imported here so that importing this module (or running --help)
    # does not create the LLM or search tool, or require API keys.
    from crewai import Crew, Process
    from agents import researcher, writer
    from tasks import research_task, write_task

    return Crew(
        agents=[researcher, writer],
        tasks=[research_task, write_task],
        process=Process.sequential,
    )

def main(argv=None):
    args = parse_args(argv)
    result = build_crew().kickoff(inputs={"topic": args.topic})
    print(result)


if __name__ == "__main__":
    main()