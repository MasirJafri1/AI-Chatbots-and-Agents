def get_research_result(assistant, query, submitted, previous_result=None):
    if not submitted or not query.strip():
        return previous_result

    response = assistant.run(query.strip(), stream=False)
    return response.content