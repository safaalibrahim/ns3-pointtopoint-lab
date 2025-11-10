#include "ns3/core-module.h"
#include "ns3/network-module.h"
#include "ns3/internet-module.h"
#include "ns3/point-to-point-module.h"
#include "ns3/applications-module.h"
#include "ns3/flow-monitor-module.h"
#include "ns3/traffic-control-module.h"

using namespace ns3;

static std::ofstream g_queueCsv;

static void
EnqueueTrace (Ptr<const Packet> p)
{
  g_queueCsv << Simulator::Now ().GetSeconds () << ",enqueue," << p->GetSize () << "\n";
}
static void
DequeueTrace (Ptr<const Packet> p)
{
  g_queueCsv << Simulator::Now ().GetSeconds () << ",dequeue," << p->GetSize () << "\n";
}
static void
DropTrace (Ptr<const Packet> p)
{
  g_queueCsv << Simulator::Now ().GetSeconds () << ",drop," << p->GetSize () << "\n";
}

int
main (int argc, char *argv[])
{
  double simTime = 10.0;          // sekunder
  std::string dataRate = "10Mbps";
  std::string delay = "2ms";
  bool enableErrors = false;
  double ber = 1e-6;              // bit error rate
  std::string queueType = "DropTail";
  uint32_t queueSizePkts = 100;
  std::string appRate = "50Mbps"; // OnOff app data rate
  uint16_t port = 5000;

  CommandLine cmd;
  cmd.AddValue ("simTime", "Simulation time (s)", simTime);
  cmd.AddValue ("dataRate", "Link data rate", dataRate);
  cmd.AddValue ("delay", "Link propagation delay", delay);
  cmd.AddValue ("enableErrors", "Enable rate error model", enableErrors);
  cmd.AddValue ("ber", "Bit error rate if errors enabled", ber);
  cmd.AddValue ("queueType", "Queue type: DropTail or CoDel", queueType);
  cmd.AddValue ("queueSizePkts", "Queue size (packets)", queueSizePkts);
  cmd.AddValue ("appRate", "OnOff application rate", appRate);
  cmd.Parse (argc, argv);

  NodeContainer nodes;
  nodes.Create (2);

  PointToPointHelper p2p;
  p2p.SetDeviceAttribute ("DataRate", StringValue (dataRate));
  p2p.SetChannelAttribute ("Delay", StringValue (delay));

  // Välj kö (MAC nivå på P2P)
  if (queueType == "DropTail")
  {
    p2p.SetQueue ("ns3::DropTailQueue<Packet>",
                  "MaxSize", QueueSizeValue (QueueSize (QueueSizeUnit::PACKETS, queueSizePkts)));
  }
  else if (queueType == "CoDel")
  {
    // CoDel via TrafficControl (kö ligger under TC layer)
  }

  NetDeviceContainer devs = p2p.Install (nodes);

  // Valfri felförstörelse på mottagarsidan (PHY)
  if (enableErrors)
  {
    Ptr<RateErrorModel> em = CreateObject<RateErrorModel> ();
    em->SetUnit (RateErrorModel::ERROR_UNIT_BIT);
    em->SetRate (ber);
    devs.Get (1)->SetAttribute ("ReceiveErrorModel", PointerValue (em));
  }

  InternetStackHelper internet;
  internet.Install (nodes);

  Ipv4AddressHelper ipv4;
  ipv4.SetBase ("10.1.1.0", "255.255.255.0");
  Ipv4InterfaceContainer ifs = ipv4.Assign (devs);

  // Trafik: OnOff (UDP) från node 0 -> node 1
  uint32_t payload = 1000;
  OnOffHelper onoff ("ns3::UdpSocketFactory",
                     InetSocketAddress (ifs.GetAddress (1), port));
  onoff.SetAttribute ("DataRate", StringValue (appRate));
  onoff.SetAttribute ("PacketSize", UintegerValue (payload));
  onoff.SetAttribute ("OnTime", StringValue ("ns3::ConstantRandomVariable[Constant=1]"));
  onoff.SetAttribute ("OffTime", StringValue ("ns3::ConstantRandomVariable[Constant=0]"));
  ApplicationContainer sender = onoff.Install (nodes.Get (0));
  sender.Start (Seconds (0.5));
  sender.Stop (Seconds (simTime - 0.1));

  PacketSinkHelper sink ("ns3::UdpSocketFactory",
                         InetSocketAddress (Ipv4Address::GetAny (), port));
  ApplicationContainer receiver = sink.Install (nodes.Get (1));
  receiver.Start (Seconds (0.0));
  receiver.Stop (Seconds (simTime));

  // Tracing (pcap + ascii)
  p2p.EnablePcapAll ("p2p");
  AsciiTraceHelper ascii;
  p2p.EnableAsciiAll (ascii.CreateFileStream ("p2p.tr"));

  // Queue traces (MAC enqueue/dequeue/drop)
  g_queueCsv.open ("queue_events.csv");
  g_queueCsv << "time,event,bytes\n";
  // TX-enhet på node 0 (index 0)
  Ptr<PointToPointNetDevice> txDev = DynamicCast<PointToPointNetDevice> (devs.Get (0));
  txDev->GetQueue ()->TraceConnectWithoutContext ("Enqueue", MakeCallback (&EnqueueTrace));
  txDev->GetQueue ()->TraceConnectWithoutContext ("Dequeue", MakeCallback (&DequeueTrace));
  txDev->GetQueue ()->TraceConnectWithoutContext ("Drop", MakeCallback (&DropTrace));

  // FlowMonitor
  FlowMonitorHelper fmHelper;
  Ptr<FlowMonitor> monitor = fmHelper.InstallAll ();

  // Eventuellt TrafficControl (CoDel)
  if (queueType == "CoDel")
  {
    TrafficControlHelper tch;
    tch.SetRootQueueDisc ("ns3::CoDelQueueDisc",
                          "MaxSize", StringValue (std::to_string (queueSizePkts) + "p"));
    tch.Install (devs.Get (0));
  }

  Simulator::Stop (Seconds (simTime));
  Simulator::Run ();

  monitor->CheckForLostPackets ();
  monitor->SerializeToXmlFile ("flowmon.xml", true, true);

  g_queueCsv.close ();
  Simulator::Destroy ();
  return 0;
}

