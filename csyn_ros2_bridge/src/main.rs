use anyhow::{Context as _, Result};
use flatbuffers::Follow;
use rclrs::{Context, CreateBasicExecutor, SpinOptions};
use zenoh::{Wait, config::Config};

mod generated;

const DEFAULT_CONNECT: &str = "tcp/127.0.0.1:7447";

fn open_zenoh(connect: &str) -> Result<zenoh::Session> {
    let mut config = Config::default();
    config
        .insert_json5("mode", "\"client\"")
        .map_err(|error| anyhow::anyhow!("failed to configure Zenoh client mode: {error}"))?;
    config
        .insert_json5("connect/endpoints", &format!("[\"{connect}\"]"))
        .map_err(|error| anyhow::anyhow!("failed to configure Zenoh endpoint: {error}"))?;
    zenoh::open(config)
        .wait()
        .map_err(|error| anyhow::anyhow!("failed to connect to Zenoh at {connect}: {error}"))
}

fn main() -> Result<()> {
    let mut executor = Context::default_from_env()
        .context("failed to initialize ROS 2")?
        .create_basic_executor();
    let node = executor
        .create_node("csyn_ros2_bridge")
        .context("failed to create ROS 2 node")?;

    let ros_prefix = std::env::var("CSYN_ROS_PREFIX").unwrap_or_else(|_| "/csyn".into());
    let ros_topic = format!("{}/vehicle_health", ros_prefix.trim_end_matches('/'));
    let publisher = node
        .create_publisher::<csyn_msgs::msg::VehicleHealth>(ros_topic.as_str())
        .context("failed to create the ROS vehicle_health publisher")?;

    let connect = std::env::var("CSYN_CONNECT").unwrap_or_else(|_| DEFAULT_CONNECT.into());
    let session = open_zenoh(&connect)?;
    let _subscriber = session
        .declare_subscriber("**/synapse/v1/topic/vehicle_health")
        .callback(move |sample| {
            let payload = sample.payload().to_bytes();
            if payload.len() != std::mem::size_of::<synapse_fbs::topic::VehicleHealthData>() {
                eprintln!(
                    "dropping {}: vehicle_health payload is {} bytes, expected {}",
                    sample.key_expr(),
                    payload.len(),
                    std::mem::size_of::<synapse_fbs::topic::VehicleHealthData>(),
                );
                return;
            }
            // The exact-size check makes following the fixed-layout struct safe.
            let wire = unsafe { synapse_fbs::topic::VehicleHealthData::follow(&payload, 0) };
            let message = csyn_msgs::msg::VehicleHealth {
                data: generated::vehicle_health_data_from_synapse(wire),
            };
            if let Err(error) = publisher.publish(message) {
                eprintln!("failed to publish ROS vehicle_health: {error}");
            }
        })
        .wait()
        .map_err(|error| anyhow::anyhow!("failed to subscribe to vehicle_health: {error}"))?;

    println!(
        "csyn_ros2_bridge {} (synapse_fbs {}, Zenoh {}, ROS {})",
        env!("CARGO_PKG_VERSION"),
        synapse_fbs::VERSION,
        connect,
        ros_topic,
    );

    let errors = executor.spin(SpinOptions::default());
    if let Some(error) = errors.into_iter().next() {
        return Err(error).context("ROS 2 executor stopped with an error");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    #[test]
    fn vehicle_health_fixed_payload_round_trips() {
        let wire = synapse_fbs::topic::VehicleHealthData::new(
            42, 1, 2, 3, 4, 5, 6, 700, 1200, -3, 4, 5, 88, 2, 7, 4, 99, 1,
        );
        let ros = crate::generated::vehicle_health_data_from_synapse(&wire);
        let round_trip = crate::generated::vehicle_health_data_to_synapse(&ros);

        assert_eq!(wire, round_trip);
        assert_eq!(ros.timestamp_us, 42);
        assert_eq!(ros.battery_remaining_pct, 88);
    }
}
