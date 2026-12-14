from orchestrator.pipeline import run_pipeline

def run():
    user_input = input("Enter your app idea: ")
    run_pipeline(user_input)

if __name__ == "__main__":
    run()