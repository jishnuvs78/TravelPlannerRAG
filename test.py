from tools.tavily_tool import tavily_search
from backend import run_travel_agent

user_query = input("Enter your travel query: ")

res = run_travel_agent(
    user_input=user_query,
    thread_id="test_thread_123" 
    )

print("\nFinal Answer:\n")
print(res["answer"])