# Test procedure: monitor and equipment together

The automated tests cover the logic. This checks by hand what an operator sees.
Start with `run.py`, wait for **Good**, then do the steps in order. Untick each box
and wait for **Good** before the next step.

| # | Do this | Expect | Pass? | Date |
| --- | --- | --- | --- | --- |
| 1 | Tick **Supply voltage drops** | Fault within 3 seconds. Advice says to measure the supply | | |
| 2 | Press **Run self-test** while step 1 is ticked | The log names the power supply | | |
| 3 | Tick **Fan stops** | Fault within 5 seconds, then the temperature climbs past 75 °C | | |
| 4 | Tick **Airflow is blocked** and press **Run self-test** | A temperature warning, but the self-test finds nothing | | |
| 5 | Tick **Some messages arrive damaged** | Warning. The damaged count at the top goes up | | |
| 6 | Tick **Some messages go missing** | Warning. The missed count goes up, the damaged count does not | | |
| 7 | Tick **Readings stop** | Unknown within 3 seconds. Every value says "was" | | |
| 8 | Tick **Readings freeze**, then press **Restart unit** and confirm | Unknown, then a reconnect, then Good | | |
| 9 | Set fan power to 100% | Fan near 5000 rpm, no alarm on the way | | |
| 10 | Close the equipment window | Unknown. The three command buttons turn grey | | |
