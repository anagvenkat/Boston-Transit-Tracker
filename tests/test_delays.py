from feed import NOW, predictions, routes, stop_call

from train_delays.delays import (
    next_departures,
    parse_lines,
    parse_trains,
    summarize,
    worst_first,
)


def trains(*calls):
    return parse_trains(predictions(*calls), NOW)


def test_delay_is_predicted_minus_scheduled_at_the_next_stop():
    [train] = trains(
        stop_call(seq=30, arr=12, sched_arr=2, stop="Harvard"),
        stop_call(seq=10, arr=-3, sched_arr=-8, stop="South Station"),
        stop_call(seq=20, arr=4, sched_arr=-3, stop="Park Street"),
    )
    assert train.next_stop == "Park Street"
    assert train.delay_minutes == 7
    assert train.is_late


def test_early_train_has_negative_delay_and_is_not_late():
    [train] = trains(stop_call(arr=3, sched_arr=5))
    assert train.delay_minutes == -2
    assert not train.is_late


def test_first_stop_compares_departures():
    [train] = trains(stop_call(dep=6, sched_dep=0))
    assert train.departing
    assert train.delay_minutes == 6


def test_arrival_is_never_compared_with_departure():
    [train] = trains(stop_call(arr=4, dep=6, sched_dep=5))
    assert train.departing
    assert train.delay_minutes == 1


def test_train_without_a_schedule_has_unknown_delay():
    [train] = trains(stop_call(arr=4, relationship="ADDED"))
    assert train.delay_minutes is None
    assert not train.is_late


def test_skipped_stops_are_passed_over():
    [train] = trains(
        stop_call(seq=1, sched_arr=2, relationship="SKIPPED", stop="Charles/MGH"),
        stop_call(seq=2, stop="Kendall/MIT", sched_arr=3),  # No time and no status: not served.
        stop_call(seq=3, arr=5, sched_arr=5, stop="Central"),
    )
    assert train.next_stop == "Central"


def test_cancelled_train_is_reported_until_its_scheduled_time():
    [train] = trains(
        stop_call(seq=1, sched_dep=-5, relationship="CANCELLED", stop="South Station"),
        stop_call(seq=2, sched_arr=5, relationship="CANCELLED", stop="Back Bay"),
    )
    assert train.cancelled
    assert train.delay_minutes is None
    assert train.next_stop == "Back Bay"
    assert trains(stop_call(sched_dep=-5, relationship="CANCELLED")) == []


def test_status_only_train_is_kept_after_its_scheduled_time():
    [train] = trains(stop_call(sched_dep=-10, status="Delayed"))
    assert train.status == "Delayed"
    assert train.delay_minutes is None


def test_distant_trains_are_hidden_unless_they_were_due_by_now():
    assert trains(stop_call(dep=90, sched_dep=90)) == []
    [train] = trains(stop_call(dep=90, sched_dep=0))
    assert train.delay_minutes == 90


def test_finished_trips_are_hidden():
    assert trains(stop_call(arr=-2, sched_arr=-2)) == []


def test_summary_follows_mbta_line_order_and_counts_only_known_delays():
    running = trains(
        stop_call("a", arr=7, sched_arr=0),
        stop_call("b", arr=2, sched_arr=1),
        stop_call("c", arr=3),
        stop_call("d", sched_arr=9, relationship="CANCELLED"),
        stop_call("e", route="CR-Worcester", arr=3),
    )
    red, worcester = summarize(parse_lines(routes()), running)
    assert (red.line.name, red.trains, red.compared, red.late, red.cancelled) == (
        "Red Line", 3, 2, 1, 1,
    )  # fmt: skip
    assert red.median_delay == 4
    assert worcester.median_delay is None


def test_worst_first_order():
    running = trains(
        stop_call("unknown", arr=3),
        stop_call("early", arr=1, sched_arr=3),
        stop_call("late", arr=9, sched_arr=0),
        stop_call("cancelled", sched_arr=9, relationship="CANCELLED"),
    )
    assert [t.trip_id for t in worst_first(running)] == ["cancelled", "late", "early", "unknown"]


def test_next_departures_limits_each_destination_but_not_cancellations():
    running = trains(
        stop_call("n4", dep=20, sched_dep=20),
        stop_call("n1", dep=1, sched_dep=1),
        stop_call("gone", sched_dep=2, relationship="CANCELLED"),
        stop_call("n2", dep=5, sched_dep=5),
        stop_call("n3", dep=9, sched_dep=9),
        stop_call("s1", dep=25, sched_dep=25, headsign="Ashmont"),
    )
    assert [t.trip_id for t in next_departures(running)] == ["n1", "gone", "n2", "n3", "s1"]


def test_train_terminates_where_it_only_arrives():
    [ending] = trains(stop_call(arr=3, sched_arr=3))
    [passing] = trains(stop_call(arr=3, dep=4))
    [cancelled] = trains(stop_call(sched_arr=3, relationship="CANCELLED"))
    assert ending.terminates
    assert not passing.terminates
    assert cancelled.terminates
