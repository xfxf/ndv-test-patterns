===============================================================================
Introduction
===============================================================================

=======
Purpose
=======

This archive contains a TV broadcast signal and audio/video assets for a
companion that can be played in sync with the TV broadcast.

If the companion and TV uses HbbTV 2.0 / DVB CSS protocols to
synchronise with each other, then the audio and video playing on both devices
should be tightly synchronised.

The rest of this README gives details about:

  * What is in this archive
  * How to play the broadcast stream into a TV
  * Parameters that a companion will need to know to synchronise

For more information about:

    HbbTV 2.0 - see http://hbbtv.org/resource-library/#specifications
    DVB CSS   - see http://www.etsi.org/standards-search#search=TS103286



=======
Licence
=======

All files in this archive are licensed under Creative Commons Attribution 3.0:

    http://creativecommons.org/licenses/by/3.0/

In summary, this means you can freely reuse and distribute this content if you
provide proper attribution. This includes commercial use.

The attributions you must make are:

 * For audio and video for "Tears of Steel"
   (c) Blender Foundation | mango.blender.org

 * For all other audio, video and metadata:
   (c) British Broadcasting Corporation | www.bbc.co.uk/rd

NOTE: The HbbTV application that is launched when watching the broadcast is
      served from a BBC internet server and is (c) BBC. It is not included
      under this Creative Commons licence.



===============
Contact Details
===============

This archive has been created by BBC Research and Development, by:

  * Rajiv Ramdhany, rajiv 'dot' ramdhany 'at' bbc.co.uk
  * Matt Hammond, matt 'dot' hammond 'at' bbc.co.uk




===============================================================================
Details of broadcast and companion streams
===============================================================================

The files in this package are as follows:

    simple-free-sync-seq-1/

        mux.ts.24mbit.with_temi.ts    ... the broadcast transport stream

        channel_*.companion/     ... companion content for channels A, B and C
            video.mp4            ...   video (h264 and aac)
            audio.mp3            ...   audio (mp3)
            audio.aac            ...   audio (aac)
            metadata.json        ...   flash+beep times (A and B only)

        channel_*.tv/            ... data about TV channels A and B
            metadata.json        ...   flash+beep times



The broadcast is a DVB MPEG Transport Stream, stored as a .ts file.  The TV
must support HbbTV 2.0 "media synchronisation" (or DVB CSS) for companions to
be able to synchronise with it.

The transport stream includes metadata that will launch an HbbTV application
on the TV when you tune to that channel. This application enables the
synchronisation functions of the TV so that companions can synchronise. This
application is retrieved from a server on the internet, and so the TV must be
internet connected for this to happen.

The transport stream contains 3 channels 'A', 'B', and 'C':

    Channel 'A' : a timing test sequence containing flashes and beeps
    Channel 'B' : a timing test sequence containing flashes and beeps
    Channel 'C' : the blender foundation short film "Tears of Steel"

The corresponding companion assets for each channel are the same audio and video
content as is shown on the TV. This makes it easy to see if it is synchronised
by checking if both devices are showing the same picture or playing the same
sound.

For both TV and companion, for channels 'A' and 'B' there is a metadata file
that lists the times of the flashes and beeps. This can be used to calibrate
the TV or companion by using this open source project:

    https://github.com/bbc/dvbcss-synctiming



======================================
Playing the transport stream into a TV
======================================

The transport stream needs to be modulated to convert it from a file to a
broadcast signal that can be fed into a TV. An off-the-shelf "USB DVB-T
Modulator" can cost as little as $200, and some (such as those used by
Opencaster) are well supported.

    +----------------+          +-----------+                 +------+
    |      PC        |          |   DVB-T   |                 |      |
    |                | --USB--> |           | --coax-cable--> |  TV  |
    | Plays .ts file |          | modulator |                 |      |
    +----------------+          +-----------+                 +------+
                                                                 |
                                                                 |
                                                              Internet
                                                             connection

(As mentioned above, the TV must be connected to the internet if the HbbTV 2.0
app is to launch and enable the synchronisation functions)

The DVB-T modulation parameters need to be as follows:

    64 QAM
    FEC 2/3
    1/32 guard interval
    8k FFT

    (bitrate = 24.128342 Mbit/s)

The stream has been authored to match this bitrate exactly.

Once the TV's aerial input is connected (via a wire) to the output of the
modulator, all that is needed is to do a channel scan/re-tuning/setup of the
TV for it to pick up the signal.



================================
Parameters needed by a companion
================================

For each of the channels, the TV will output the following content-ID via the
CSS-CII protocol (see DVB CSS specifications):

    ----------------------------------------------------------------------
    Channel    Content ID
    ----------------------------------------------------------------------
    A          dvb://ffff.fffe.044d;03e9~20150331T1500Z--PT00H15M
    B          dvb://ffff.fffe.044e;07d1~20150331T1500Z--PT00H15M
    C          dvb://ffff.fffe.044f;0bb9~20150331T1500Z--PT00H15M
    ----------------------------------------------------------------------

The companion will use these to know which channel the TV is currently tuned
to.

For each channel, there are several timelines available. The companion can
freely choose which it wishes to use for synchronising via the CSS-TS protocol.
Here are the options available:

    ----------------------------------------------------------------------
    Channel   Timeline-Selector                 Tick rate     Starts at
    ----------------------------------------------------------------------
    A         urn:dvb:css:timeline:pts          90 kHz           900000
    A         urn:dvb:css:timeline:temi:1:128   1000 Hz               0

    B         urn:dvb:css:timeline:pts          90 kHz          7200000
    B         urn:dvb:css:timeline:temi:1:128   1000 Hz               0

    C         urn:dvb:css:timeline:pts          90 kHz          1800000
    C         urn:dvb:css:timeline:temi:1:128   1000 Hz               0
    ----------------------------------------------------------------------

The timeline selector is the string the companion sends to the TV to request
the particular timeline.

The tick rate is the units of that timeline - i.e. how many ticks per second.

The 'starts at' value is what tick value the timeline has at the beginning of
the video on each channel. This corresponds to the  beginning (time zero) for
the companion audio/video files.
