# evaluation/dataset.py
"""Fixed benchmark dataset of 10 diverse application specifications."""

from typing import List, Dict, Any


BENCHMARK_PROMPTS: List[Dict[str, Any]] = [
    {
        "id": "PROMPT_01_BLOG",
        "category": "Content Management",
        "prompt": "A modern blogging and publication platform with articles, authors, categories, and reader comments.",
        "expected_entities": ["Post", "Author", "Comment", "Category"],
        "required_features": ["Publish post", "List posts", "Add comment", "Filter category"],
        "description": "Tests text-heavy editorial workflow and comment-post relational structures."
    },
    {
        "id": "PROMPT_02_TASK_MANAGER",
        "category": "Productivity",
        "prompt": "A collaborative task and project management application where team members can assign tasks, set priority levels, and track task completion status across projects.",
        "expected_entities": ["Task", "Project", "User"],
        "required_features": ["Create task", "Assign user", "Update status", "List projects"],
        "description": "Tests project-task parent-child entity modeling and user assignments."
    },
    {
        "id": "PROMPT_03_CRM",
        "category": "Enterprise Sales",
        "prompt": "A customer relationship management (CRM) portal to track sales leads, customer contacts, sales pipelines, and business deals with deal amounts.",
        "expected_entities": ["Lead", "Contact", "Deal", "Company"],
        "required_features": ["Create lead", "Convert deal", "Track revenue", "List contacts"],
        "description": "Tests financial numeric field validation and multi-entity relationship mapping."
    },
    {
        "id": "PROMPT_04_HOSPITAL",
        "category": "Healthcare",
        "prompt": "A hospital patient management and appointment scheduling portal with doctors, medical departments, patient profiles, and scheduled visit appointments.",
        "expected_entities": ["Doctor", "Patient", "Department", "Appointment"],
        "required_features": ["Register patient", "Book appointment", "Assign doctor", "List departments"],
        "description": "Tests DateTime scheduling sanitization and healthcare domain relations."
    },
    {
        "id": "PROMPT_05_ECOMMERCE",
        "category": "E-Commerce",
        "prompt": "An online retail store with products, inventory pricing, customer shopping carts, checkout orders, and customer billing profiles.",
        "expected_entities": ["Product", "User", "Order", "CartItem"],
        "required_features": ["Browse catalog", "Add to cart", "Place order", "Track inventory"],
        "description": "Tests Float price sanitization, cart item quantities, and order totals."
    },
    {
        "id": "PROMPT_06_INVENTORY",
        "category": "Supply Chain",
        "prompt": "A warehouse supply chain inventory tracking system managing stock items, storage warehouses, item suppliers, and replenishment purchase orders.",
        "expected_entities": ["Item", "Warehouse", "Supplier", "PurchaseOrder"],
        "required_features": ["Track stock quantity", "Receive supplier shipment", "Assign warehouse", "List items"],
        "description": "Tests relational supply-chain structures and integer stock thresholds."
    },
    {
        "id": "PROMPT_07_HOTEL_BOOKING",
        "category": "Hospitality",
        "prompt": "A boutique hotel reservation system managing hotel rooms, room categories, guest reservations, check-in check-out dates, and guest service bills.",
        "expected_entities": ["Room", "Guest", "Reservation", "Payment"],
        "required_features": ["Check room availability", "Book stay", "Calculate room bill", "Record guest details"],
        "description": "Tests date interval fields, room pricing, and guest reservation mapping."
    },
    {
        "id": "PROMPT_08_SUPPORT_TICKET",
        "category": "Customer Support",
        "prompt": "An IT support ticket desk where customers submit technical support issues, technicians assign urgency priorities, and agents post reply responses.",
        "expected_entities": ["Ticket", "Customer", "Agent", "TicketResponse"],
        "required_features": ["File support ticket", "Assign technician", "Update ticket priority", "Post reply"],
        "description": "Tests workflow state transitions (Open -> In Progress -> Resolved)."
    },
    {
        "id": "PROMPT_09_PROJECT_SPRINT",
        "category": "Software Engineering",
        "prompt": "An agile software development sprint planner with sprints, user stories, software bugs, and developer assignments with story points.",
        "expected_entities": ["Sprint", "Story", "Bug", "Developer"],
        "required_features": ["Plan sprint", "Create story", "Log software bug", "Assign points"],
        "description": "Tests agile software development tracking and numeric story point metrics."
    },
    {
        "id": "PROMPT_10_RESTAURANT_ORDERS",
        "category": "Food & Beverage",
        "prompt": "A restaurant dining management app with food menu items, dining tables, live customer orders, order items, and billing receipts.",
        "expected_entities": ["MenuItem", "DiningTable", "Order", "OrderItem"],
        "required_features": ["List menu items", "Create table order", "Add order items", "Print billing receipt"],
        "description": "Tests restaurant table-order relationships and dining receipt totals."
    }
]
