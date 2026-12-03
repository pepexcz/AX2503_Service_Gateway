"""Interactive, deliberately non-enabling AX2503 UART test application."""

from ax2503 import Ax2503Controller, AXIS_ADDRESSES


controller = Ax2503Controller()


def ask_yes(prompt):
    return input(prompt + " (y/N): ").strip().lower() == "y"


def safety_confirmed():
    print("\nSAFETY CHECK - all three conditions must be true:")
    mechanics = ask_yes("Mechanics are secured and the motion area is clear")
    step_dir_quiet = ask_yes("STEP/DIR cannot emit unexpected pulses")
    stop_ok = ask_yes("An independent hardware stop is available and tested")
    return mechanics and step_dir_quiet and stop_ok


def show_result(label, result):
    if isinstance(result, dict) and result.get("reason"):
        print(label + ": " + result["reason"])
        return
    print(label + ":")
    print(result)


def show_enable_result(label, result):
    results = result if isinstance(result, list) else [result]
    for item in results:
        print(label + " - axis " + str(item.get("address", "?")) + ":")
        if item.get("reason"):
            print("  Not sent: " + item["reason"])
            continue
        print("  EN sent: " + str(item["command_sent"]))
        print("  EN response received: " + str(item["command_response_received"]))
        print("  Software-enable state, READY raw reply: "
              + str(item["software_enable_reply"]))
        print("  Power-stage state, ACTIVE raw reply: "
              + str(item["power_stage_reply"]))
        print("  HW-enable state, REMOTE raw reply: "
              + str(item["hardware_enable_reply"]))
        print("  Drive error, ERRCODE raw reply: "
              + str(item["drive_error_reply"]))


def manual_command():
    command = input("ASCII command (CR added automatically): ").strip()
    if not command:
        return
    if command.upper() == "EN":
        if safety_confirmed():
            address_text = input("Axis address (7, 6, 5): ").strip()
            try:
                address = int(address_text)
                show_enable_result(
                    "ENABLE result", controller.enable_axis(address, True)
                )
            except ValueError as exc:
                print("Invalid address: " + str(exc))
        else:
            print("Enable cancelled; no EN was sent.")
        return
    try:
        show_result("Command result", controller.send_command(command))
    except ValueError as exc:
        print("Invalid command: " + str(exc))


def enable_one():
    try:
        address = int(input("Axis address (7, 6, 5): ").strip())
        if address not in AXIS_ADDRESSES:
            raise ValueError("address must be one of 7, 6, 5")
    except ValueError as exc:
        print("Invalid address: " + str(exc))
        return
    if safety_confirmed():
        show_enable_result(
            "ENABLE result", controller.enable_axis(address, confirmed=True)
        )
    else:
        print("Enable cancelled; no EN was sent.")


def enable_all():
    if safety_confirmed():
        show_enable_result(
            "ENABLE_ALL results", controller.enable_all(confirmed=True)
        )
    else:
        print("Enable cancelled; no EN was sent.")


def print_menu():
    print("\nAX2503 Serial Controller - read-only by default")
    print("UART1: GP4 TX / GP5 RX, 9600 8N1")
    print("1 - UART loopback test (AX2503 must be disconnected)")
    print("2 - Scan (SCAN and VER probes; verify SCAN in the drive manual first)")
    print("3 - Read status for one axis")
    print("4 - Read status for all axes")
    print("5 - Send a manual ASCII command")
    print("6 - Enable one axis (safety confirmation required)")
    print("7 - Enable all axes (safety confirmation required)")
    print("8 - Disable one axis")
    print("9 - Disable all axes")
    print("0 - Exit")


def main():
    print("No command is sent automatically at startup. No automatic EN.")
    print("First perform UART loopback with the AX2503 disconnected.")
    while True:
        print_menu()
        choice = input("> ").strip()
        if choice == "1":
            controller.loopback_test()
        elif choice == "2":
            show_result("Scan", controller.scan_axes())
        elif choice == "3":
            try:
                address = int(input("Axis address (7, 6, 5): ").strip())
                show_result("Status", controller.read_status(address))
            except ValueError as exc:
                print("Invalid address: " + str(exc))
        elif choice == "4":
            for address in AXIS_ADDRESSES:
                show_result("Axis " + str(address), controller.read_status(address))
        elif choice == "5":
            manual_command()
        elif choice == "6":
            enable_one()
        elif choice == "7":
            enable_all()
        elif choice == "8":
            try:
                address = int(input("Axis address (7, 6, 5): ").strip())
                show_result("DIS result", controller.disable_axis(address))
            except ValueError as exc:
                print("Invalid address: " + str(exc))
        elif choice == "9":
            show_result("DISABLE_ALL results", controller.disable_all())
        elif choice == "0":
            print("No further UART command sent.")
            break
        else:
            print("Choose a menu item from 0 to 9.")


if __name__ == "__main__":
    main()
