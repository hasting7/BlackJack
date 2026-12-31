# Blackjack Game Setup and Installation

This document provides instructions on how to set up and play the Blackjack game.

## In the works

### 1. Animations and responsiveness
- [x] Move network calls off the drawing thread
- [x] Speed up dealing and discarding, and deal the dealer along with the players
- [x] Remove discarded cards from the canvas and make the deck visibly shrink
- [x] Load each card image once

### 2. Server and networking
- [ ] Clean up after disconnected players and add a turn timer
- [ ] Add message boundaries (newline or length prefix)
- [ ] Have the server set starting money and control who can start or end a hand
- [ ] Make the server address configurable and allow names with spaces

### 3. Game rules and state
- [ ] Blackjack against dealer blackjack should push (it currently pays 2.5x)
- [ ] Check for dealer blackjack with a ten showing, not only an Ace
- [ ] `toggle_ready` should report success when it works
- [x] Seat 0 should not be treated as "all seats" in `done_dealing`

### 4. UI
- [ ] Add Hit, Stand, Double and Ready buttons
- [ ] Show server errors such as a rejected bet
- [ ] Allow closing the window during a hand
- [ ] Add a resizable layout and a join screen

### 5. Setup and cleanup
- [ ] Fix the run instructions (script name, `B` to bet, what `R` does)
- [ ] Add tests
- [ ] Separate build tools from runtime requirements

---

## Prerequisites
Before you begin, make sure you have the following installed on your system:

- **Python** (version 3.6 or higher)
- **Git** (optional for cloning the repository)

If you do not have Python installed, you can download it from the official site: [Python Downloads](https://www.python.org/downloads/).

---

## 1. **Installation and Setup**

### For Windows Users:

1. **Clone the repository or download the project files** to your desired directory.
2. **Navigate to the project folder**:
   - Open Command Prompt (CMD) and run the following command:
     ```sh
     cd path\to\your\project
     ```

3. **Set up a virtual environment**:
   - Run the following command to create a virtual environment:
     ```sh
     py -m venv .venv
     ```

4. **Activate the virtual environment**:
   - Run this command to activate the virtual environment:
     ```sh
     .venv\Scripts\activate
     ```

   If `py` doesn't work, try using `python` or `python3` instead.

5. **Install dependencies**:
   - Once the virtual environment is activated, install the required dependencies by running:
     ```sh
     pip install -r requirements.txt
     ```

   If you do not have `pip` installed, you can try the following alternative:
   ```sh
   py -m pip install -r requirements.txt
   ```

---

### For Mac Users:

1. **Clone the repository or download the project files** to your desired directory.
2. **Navigate to the project folder**:
   - Open Terminal and run the following command:
     ```sh
     cd /path/to/your/project
     ```

3. **Set up a virtual environment**:
   - Run the following command to create a virtual environment:
     ```sh
     py -m venv .venv
     ```

4. **Activate the virtual environment**:
   - Run this command to activate the virtual environment:
     ```sh
     source .venv/bin/activate
     ```

5. **Install dependencies**:
   - Once the virtual environment is activated, install the required dependencies by running:
     ```sh
     pip install -r requirements.txt
     ```

   If you do not have `pip` installed, you can try the following alternative:
   ```sh
   py -m pip install -r requirements.txt
   ```

---

## 2. **Playing the Game**

### Running the Game

1. After completing the setup, **run the game** by executing the `VisualBoard.py` script:
   - For Windows or Mac, simply run:
     ```sh
     python VisualizedBoard.py
     ```

### Game Controls

Once the game is running, you can interact with it using the following keybindings:

- **Q**: Leave the game
- **Spacebar**: Ready or Hit (draw a card)
- **S**: Stand (end your turn)
- **D**: Double (double your bet and draw one more card)
- **R**: Reset

---

## 3. **Additional Notes**

- **Virtual Environment**: It is recommended to use the virtual environment to avoid conflicts with system-wide Python packages.
- **Dependencies**: All dependencies required to run the game are listed in `requirements.txt`. This file is automatically created by running `pip freeze > requirements.txt` after installing all necessary packages.
