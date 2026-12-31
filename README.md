# Blackjack Game Setup and Installation

This document provides instructions on how to set up and play the Blackjack game.

## In the works

### 1. Animations and responsiveness
- [x] Move network calls off the drawing thread
- [x] Speed up dealing and discarding, and deal the dealer along with the players
- [x] Remove discarded cards from the canvas and make the deck visibly shrink
- [x] Load each card image once

### 2. Server and networking
- [x] Clean up after disconnected players, let them rejoin, and add a turn timer
- [x] Add message boundaries (newline or length prefix)
- [x] Have the server set starting money and control who can start or end a hand
- [x] Make the server address configurable and allow names with spaces
- [x] Push table updates from the server instead of polling

### 3. Game rules and state
- [x] Blackjack against dealer blackjack should push (it paid 2.5x)
- [x] Check for dealer blackjack with a ten showing, not only an Ace
- [x] `toggle_ready` should report success when it works
- [x] Seat 0 should not be treated as "all seats" in `done_dealing`

### 4. UI
- [x] Add Hit, Stand, Double and Ready buttons
- [x] Show server errors such as a rejected bet
- [x] Allow closing the window during a hand
- [x] Add a resizable layout and a join screen

### 5. Setup and cleanup
- [x] Fix the run instructions (script name, `B` to bet, what `R` does)
- [ ] Add tests (rules and server are covered, run `python3 -m unittest`)
- [ ] Separate build tools from runtime requirements

---

## Prerequisites
Before you begin, make sure you have the following installed on your system:

- **Python** (version 3.7 or higher, 3.9 to run the tests)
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

1. After completing the setup, **run the game** by executing the `VisualizedBoard.py` script:
   - For Windows or Mac, simply run:
     ```sh
     python VisualizedBoard.py
     ```

Run `python3 Server.py [port]` to host a table. To connect somewhere other than the default server:

```sh
python VisualizedBoard.py YourName --host 127.0.0.1 --port 6000
```

The client and server must be on the same version.

### Hosting and Disconnects

- The first player to join is the host, and only the host can start or end a hand. A finished hand ends by itself after 10 seconds.
- You have 30 seconds to act on your turn, after which you stand.
- If your connection drops, the game reconnects by itself. Your seat and money are held for 45 seconds, and you stand on any turn that comes up meanwhile.
- If you closed the game, rejoin with the `--token` command it printed in the terminal.

### Joining

Fill in the join screen with your name and the server, or pass a name to skip it:

```sh
python VisualizedBoard.py YourName
```

### Game Controls

Every action has a button under the table. Only the ones you can use right now are enabled.

- **B**: Place the bet made up with the chips (bet $0 to take it back)
- **Spacebar**: Ready before a hand, Hit during one
- **S**: Stand (end your turn)
- **D**: Double (double your bet and draw one more card)
- **R**: Next hand (host only)
- **Q**: Leave the game. During a hand you are asked first, and your seat is held for 45 seconds

The host also has a **Deal** button to start without waiting for everyone to be ready.

---

## 3. **Additional Notes**

- **Virtual Environment**: It is recommended to use the virtual environment to avoid conflicts with system-wide Python packages.
- **Dependencies**: All dependencies required to run the game are listed in `requirements.txt`. This file is automatically created by running `pip freeze > requirements.txt` after installing all necessary packages.
