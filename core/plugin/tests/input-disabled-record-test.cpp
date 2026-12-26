#include "../src/input-disabled-record.hpp"

#include <cstdio>
#include <cstdlib>
#include <optional>
#include <string>
#include <vector>

namespace
{
struct device_t
{
    std::string kind;
    std::string name;
    bool selected = false;
};

void require(bool condition, const char *message)
{
    if (!condition)
    {
        fprintf(stderr, "input-disabled-record-test: %s\n", message);
        std::exit(1);
    }
}

void apply(const std::string& kind, const std::optional<std::string>& record,
    std::vector<device_t>& devices)
{
    scottland::input::apply_disabled_record(kind, record, devices,
        [] (const device_t& device) -> std::optional<std::string>
        {
            return device.name;
        },
        [] (const device_t& device) { return device.kind; },
        [] (device_t& device) { device.selected = true; });
}
}

int main()
{
    std::vector<device_t> devices = {
        {"pointer", "Laptop Touchpad"},
        {"pointer", "USB mouse"},
        {"touch", "Laptop Touchpad"},
        {"tablet", "Laptop Touchpad"},
    };
    apply("touchpad", std::string("Laptop Touchpad"), devices);
    require(devices[0].selected,
        "exact-name pointer touchpad was not selected for disabling");
    require(!devices[1].selected,
        "different-name pointer was disabled");
    require(!devices[2].selected,
        "same-name touch device was treated as a touchpad");
    require(!devices[3].selected,
        "same-name tablet was treated as a touchpad");

    std::vector<device_t> touchscreen_devices = {
        {"touch", "Panel touch"},
        {"tablet", "Pen tablet"},
        {"pointer", "Panel touch"},
    };
    apply("touchscreen", std::string("Pen tablet"), touchscreen_devices);
    require(!touchscreen_devices[0].selected,
        "unrecorded touch device was disabled");
    require(touchscreen_devices[1].selected,
        "exact-name tablet was not disabled as touchscreen");
    require(!touchscreen_devices[2].selected,
        "same-name pointer was treated as touchscreen");

    std::vector<device_t> absent = {{"pointer", "Laptop Touchpad"}};
    apply("touchpad", std::nullopt, absent);
    require(!absent[0].selected,
        "absent record disabled a device");

    std::vector<device_t> malformed = {{"pointer", "Laptop Touchpad\nOther device"}};
    apply("touchpad", std::string("Laptop Touchpad\nOther device"), malformed);
    require(!malformed[0].selected,
        "malformed multi-line record disabled a device");
    return 0;
}
